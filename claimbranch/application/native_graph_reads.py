"""Bounded scientific views for linked clients. No project files or write API."""
from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from claimbranch.core.canonical import ContractError
from claimbranch.core.context import SENSITIVE
from claimbranch.core.paper_changes import NATIVE_CITATION_FIELDS
from .tui_presenters import source_signals


IDENTITY_ONLY = {'manuscript-anchor', 'critique-question'}
# Withhold a whole field on a path signal. A technical ratio such as
# 정확도/재현율 has no second slash or filename suffix.
PRIVATE_PATH = re.compile(
    r'~[\w.-]*/|(?<!\w)\.{0,2}/[^\s/]|[A-Za-z]:[\\/]|\\\\[^\\]+\\'
    r'|(?<=[^\x00-\x7f])/(?:[\w.-]+/|[\w-]+\.[\w-]+)'
    r'|/(?:Users|home|private|tmp|var|Volumes|mnt|opt|srv|root|etc|media|data|'
    r'workspace|workspaces|Library|Applications|usr|run|proc|nix)/'
)
SCOPE = ('project_id', 'episode_id', 'ref', 'digest')


def scope(view):
    return tuple(view[k] for k in SCOPE)


def safe(text):
    return isinstance(text, str) and not (SENSITIVE.search(text) or PRIVATE_PATH.search(text))


def details(kind, body):
    if kind in IDENTITY_ONLY:
        return [], ['identity only']
    lines, withheld = [], []

    def collect(source, keys, prefix=''):
        for key in keys:
            value = source.get(key)
            if value is None:
                continue
            label = prefix + key
            for item in value if isinstance(value, list) else [value]:
                if safe(item):
                    lines.append(f'{label}: {item}')
                elif label not in withheld:
                    withheld.append(label)

    extra = {
        'claim': ('role',),
        'experiment-record': ('method', 'conditions'),
        'experiment-plan': ('conditions',),
        'observation': ('run_id', 'conditions'),
        'interpretation': ('scope',),
    }
    collect(body, NATIVE_CITATION_FIELDS[kind] + extra.get(kind, ()))
    collect(body.get('metric') or {}, ('name', 'unit', 'definition', 'comparison'), 'metric.')
    collect(body.get('wording_policy') or {}, ('grade', 'limitation', 'allowed_wording',
            'required_caveats', 'banned_phrases', 'placement'), 'wording.')
    table = body.get('measurement')
    if table:
        collect(table, ('estimand',), 'table.')
        for tag in table['conditions']:
            collect(tag, ('key', 'value'), 'condition.')
        for i, column in enumerate(table['columns']):
            collect(column, ('id', 'name', 'type', 'raw_unit', 'display_unit'), f'column[{i}].')
        for i, row in enumerate(table['rows']):
            for tag in row['conditions']:
                collect(tag, ('key', 'value'), f'row[{i}].condition.')
            for j, cell in enumerate(row['cells']):
                location = f'row[{i}].cell[{j}].'
                collect(cell, ('id', 'column_id'), location)
                collect(cell['value'], ('type', 'value', 'reason'), location)
        lines.append('Current table only. Inspect cell history and artifact fidelity in the graph.')
    for index, event in enumerate(body.get('history', ())):
        collect(event, ('event_id', 'action', 'supersedes_id', 'value', 'statement', 'rationale'),
                f'history[{index}].')
    for text, _ in source_signals(body):
        if safe(text):
            lines.append(text)
        else:
            withheld.append('source label')
    return lines, withheld


@dataclass(frozen=True)
class Graph:
    scope: tuple
    entities: dict
    relations: list
    filtered: bool = False

    @classmethod
    def verified(cls, app, expected):
        view = app.service.query(app.ref, episode_id=app.episode_id)
        if scope(view) != expected or scope(app.view) != expected:
            raise ContractError('Graph changed. Ask a new question.')
        return cls.project(view)

    @classmethod
    def project(cls, view):
        if not all(safe(item) for item in scope(view)):
            raise ContractError('Graph scope unavailable.')
        entities, relations = {}, []
        filtered = bool(view.get('reporting_dependencies_outside_view'))
        for node in view['nodes']:
            name, kind = node['id'], node['kind']
            if not safe(name) or (kind not in NATIVE_CITATION_FIELDS and kind not in IDENTITY_ONLY):
                filtered = True
                continue
            lines, withheld = details(kind, node['content'])
            entities[name] = dict(name=name, entityType=kind, observations=lines, withheld=withheld)
        for edge in view['relations']:
            a, b = edge['source_id'], edge['target_id']
            if a not in entities or b not in entities:
                filtered = True
                continue
            relation = {'from': a, 'to': b, 'relationType': edge['type'], 'key': edge['key'],
                        'record_id': edge['record_id']}
            if not all(safe(value) for value in relation.values() if value is not None):
                filtered = True
                continue
            if edge['rationale']:
                if (all(entities[n]['entityType'] not in IDENTITY_ONLY for n in (a, b))
                        and safe(edge['rationale'])):
                    relation['rationale'] = edge['rationale']
                else:
                    relation['withheld'] = True
            relations.append(relation)
        return cls(scope(view), entities, relations, filtered)

    def impact(self, names, depth):
        """One shortest review path per directed edge, preserving parallel links."""
        outgoing = defaultdict(list)
        for edge in self.relations:
            a, b, kind = edge['from'], edge['to'], edge['relationType']
            if kind in ('interprets', 'expresses', 'plots', 'caption-of'):
                a, b = b, a
            elif kind not in ('supports', 'qualifies', 'challenges', 'produced',
                              'must-co-report', 'co-reported-with', 'replaces'):
                continue
            if self.entities[a]['entityType'] == 'experiment-plan':
                continue
            outgoing[a].append((b, edge))
            if kind == 'co-reported-with':
                outgoing[b].append((a, edge))
        seen, found = set(), {}
        queue = deque(([node], []) for node in names)
        while queue:
            path, keys = queue.popleft()
            node = path[-1]
            if node in seen or len(keys) >= depth:
                continue
            seen.add(node)
            for target, edge in outgoing[node]:
                next_path, links = path + [target], keys + [edge['key']]
                found.setdefault(edge['key'], dict(edge, reviewPath=next_path, relationKeys=links))
                queue.append((next_path, links))
        return list(found.values())

    def read(self, operation, arguments):
        """Memory names, with a cursor for paging the combined records and edges."""
        if not isinstance(arguments, dict):
            raise ContractError('Supply graph arguments as an object.')
        args = arguments.copy()
        cursor = args.pop('cursor', None)
        try:
            tag = sha256(encode([self.scope, operation, args])).hexdigest()
        except (TypeError, UnicodeError, RecursionError):
            raise ContractError('Invalid graph arguments.') from None
        offset = 0
        if cursor is not None:
            if not isinstance(cursor, str) or not re.fullmatch(tag + r':[1-9][0-9]{0,8}', cursor):
                raise ContractError('Stale or mismatched page. Restart the query.')
            offset = int(cursor.split(':')[1])
        detail = args.pop('observationLimit', 0 if operation == 'read_graph' else 128)
        if type(detail) is not int or not 0 <= detail <= 128:
            raise ContractError('observationLimit must be 0 to 128.')
        names, matched, depth = self._matches(operation, args)
        selected = set(names)
        if depth:
            edges = self.impact(names, depth)
        else:
            edges = [e for e in self.relations if e['from'] in selected or e['to'] in selected]
        return self._page(names, edges, matched, depth, offset, detail, tag)

    def _matches(self, operation, args):
        depth = 0
        limit = None
        if operation == 'read_graph':
            kinds = strings(args.pop('entityTypes')) if 'entityTypes' in args else None
            names = [n for n, e in self.entities.items() if kinds is None or e['entityType'] in kinds]
        elif operation == 'search_nodes':
            query = args.pop('query', None)
            limit = args.pop('limit', None)
            if not isinstance(query, str) or not query.strip() or len(query) > 512:
                raise ContractError('Provide a search term up to 512 characters.')
            if limit is not None and (type(limit) is not int or not 1 <= limit <= MAX_ITEMS):
                raise ContractError('limit must be 1 to 64.')
            query = query.casefold()
            names = [n for n, e in self.entities.items() if any(
                query in text.casefold() for text in (n, e['entityType'], *e['observations']))]
        elif operation == 'open_nodes':
            depth = args.pop('impactDepth', 0)
            if type(depth) is not int or not 0 <= depth <= 3:
                raise ContractError('impactDepth must be 0 to 3.')
            names = [n for n in strings(args.pop('names', None)) if n in self.entities]
        else:
            raise ContractError('Unknown graph read.')
        if args:
            raise ContractError('Unknown graph argument.')
        return names[:limit], len(names), depth

    def _page(self, names, edges, matched, depth, offset, detail, tag):
        total = len(names) + len(edges)
        if offset and offset >= total:
            raise ContractError('Page outside the current results.')
        result = dict(scope=dict(zip(SCOPE, self.scope)), entities=[], relations=[],
                      matched=matched, incident=len(edges), complete=False, nextCursor=None,
                      coverage=(f'Potential review paths within {depth} hops only. Reach does not imply a changed claim.'
                                if depth else 'Current view only. Follow links by name. Recheck limitations in the graph.'))
        # Charge the envelope including its longest possible continuation.
        used = len(encode(result)) + len(tag) + 16
        for i in range(offset, min(total, offset + MAX_ITEMS)):
            if i < len(names):
                group = 'entities'
                entity = self.entities[names[i]]
                lines = entity['observations']
                item = dict(entity, observations=lines[:detail], observationCount=len(lines), omitted=max(0, len(lines)-detail))
                minimal = dict(name=item['name'], entityType=item['entityType'], observations=[])
            else:
                group = 'relations'
                item = edges[i - len(names)]
                minimal = {k: v for k, v in item.items() if k not in ('rationale', 'reviewPath', 'relationKeys')}
            size = len(encode(item)) + 1
            if used + size > MAX_BYTES:
                if i > offset:
                    break
                item = dict(minimal, oversized=True)
                size = len(encode(item)) + 1
                if used + size > MAX_BYTES:
                    raise ContractError('Record identity exceeds the graph page bound.')
            used += size
            result[group].append(item)
        end = offset + len(result['entities']) + len(result['relations'])
        result['complete'] = not self.filtered and matched == len(names) and offset == 0 and end == total and not any(
            item.get('oversized') or item.get('omitted') or item.get('withheld')
            for group in ('entities', 'relations') for item in result[group])
        if end < total:
            result['nextCursor'] = f'{tag}:{end}'
        return result


MAX_ITEMS = 64
MAX_BYTES = 24576


def strings(values):
    if (not isinstance(values, list) or not 1 <= len(values) <= MAX_ITEMS
            or not all(isinstance(v, str) and 0 < len(v) <= 256 for v in values)):
        raise ContractError('Supply 1 to 64 names or entity types.')
    return list(dict.fromkeys(values))


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()

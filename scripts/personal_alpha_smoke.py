"""Exercise public personal actions in the runtime located in the current folder.

The artifact checker sends this script as code to a fresh extracted runtime. It
imports no repository tests/scripts and uses only disposable, novel content.
"""
import json
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile
import time


class Terminal:
    def __enter__(self):
        import fcntl, pty, termios
        self.fcntl,self.termios=fcntl,termios
        self.master,self.slave=pty.openpty()
        self.original=termios.tcgetattr(self.slave)
        self.process=None; self.output=b''
        self.resize(132,38)
        return self

    def __exit__(self,*_):
        if self.process is not None and self.process.poll() is None:
            self.process.kill(); self.process.wait(timeout=5)
        os.close(self.master); os.close(self.slave)

    def resize(self,width,height):
        self.fcntl.ioctl(self.slave,self.termios.TIOCSWINSZ,struct.pack('HHHH',height,width,0,0))

    def launch(self,*arguments):
        self.output=b''
        self.process=subprocess.Popen([sys.executable,'-E','-s','-B','-m','claimbranch','project',*arguments],
            stdin=self.slave,stdout=self.slave,stderr=self.slave,
            env={**os.environ,'TERM':'xterm-256color','PYTHONUTF8':'1'})

    def expect(self,text,after=0):
        deadline=time.monotonic()+12; expected=text.encode()
        while expected not in self.output[after:] and time.monotonic()<deadline:
            if select.select([self.master],[],[],.05)[0]: self.output+=os.read(self.master,65536)
            elif self.process.poll() is not None: break
        if expected not in self.output[after:] or b'Traceback' in self.output:
            raise ValueError('Personal artifact terminal did not reach '+text+': '+self.output[-1200:].decode(errors='replace'))

    def send(self,text,expected=None):
        position=len(self.output); os.write(self.master,text.encode())
        if expected: self.expect(expected,position)
        elif text=='\x1b':
            deadline=time.monotonic()+.2
            while time.monotonic()<deadline:
                if select.select([self.master],[],[],.02)[0]: self.output+=os.read(self.master,65536)

    def open_actions(self):
        position = len(self.output)
        self.send(';', 'Command prefix · ? Actions')
        if b'ACTIONS / ' in self.output[position:]:
            raise ValueError('Semicolon alone opened Actions')
        self.send('?', 'ACTIONS / ')

    def close_app(self):
        self.send('q'); self.expect('ClaimBranch closed')
        deadline=time.monotonic()+5
        while self.process.poll() is None and time.monotonic()<deadline:
            if select.select([self.master],[],[],.01)[0]: self.output+=os.read(self.master,65536)
        if self.process.wait(timeout=5)!=0: raise ValueError('Personal terminal failed to exit')
        os.write(self.master,b'shell-inputX\x7f\n')
        if not select.select([self.slave],[],[],1)[0] or os.read(self.slave,1024)!=b'shell-input\n':
            raise ValueError('Personal terminal did not restore shell input')
        if self.termios.tcgetattr(self.slave)!=self.original: raise ValueError('Terminal modes changed')


def run_personal_smoke(*, profile="episode"):
    import claimbranch
    from claimbranch.application.personal_project import PersonalProjectStore
    if not Path(claimbranch.__file__).resolve().is_relative_to(Path.cwd()):
        raise ValueError('Personal smoke imported another checkout')
    with tempfile.TemporaryDirectory(prefix='claimbranch-personal-새 연구-') as folder:
        root=Path(folder); paper=root/'paper'; work=root/'work'
        paper.mkdir(); work.mkdir(mode=0o700)
        subprocess.run(['git','init','-q',str(paper)],check=True)
        source=b'% claimbranch:start id=anchor\nUnfinished paper.\n% claimbranch:end id=anchor\n'
        manuscript=paper/'paper.tex'; manuscript.write_bytes(source)
        def command(*arguments):
            run=subprocess.run([sys.executable,'-E','-s','-B','-m','claimbranch','project',*arguments],
                               capture_output=True,text=True,encoding='utf-8',timeout=30)
            if run.returncode: raise ValueError('Personal artifact command failed: '+run.stderr[-1200:])
            return run
        init=['init','--directory',str(work),'--paper-root',str(paper),'--manuscript','paper.tex',
            '--title','Noise study','--thesis','입력 잡음은 지연에 영향을 준다.',
            '--question','어떤 입력 조건에서 지연이 바뀌는가?']
        if profile == 'paper': init += ['--profile','paper']
        preview=json.loads(command(*init,'--dry-run').stdout)
        if profile=='paper' and (preview.get('capacity',{}).get('profile')!='paper' or preview['capacity']['schema_version']!=4):
            raise ValueError('Paper smoke did not preview the registered v4 profile')
        if list(work.iterdir()): raise ValueError('Dry run wrote personal work')
        with Terminal() as t:
            t.launch(*init); t.expect('Type create'); t.send('create\r','ARGUMENT GRAPH')
            t.expect('Nearby')
            t.send(',', 'VIEW SETTINGS')
            t.send('jjjj ' + chr(12), '+4 columns')
            t.send(chr(13), 'View settings kept')
            t.send('?', 'Shortcuts'); t.send('\x1b')
            t.open_actions()
            t.send('\x1b[B'*8+'\n','DRAFT A RESULT')
            fields=['잡음에서 지연은 24 ms였다.','run-47; ten repeats','ssh://lab/run47.csv','fixed hardware',
                'latency','elapsed input to output','24','ms','clean inputs: 20 ms','other devices unmeasured',
                '이 환경에서는 잡음이 지연을 늘렸다.','입력 이외의 조건을 고정했다.']
            for i,value in enumerate(fields):
                t.send('\x1b[H'+'\x1b[B'*i+'\n','Ctrl+S keep')
                t.send('\x1b[200~'+value+'\x1b[201~\x13','Still unconfirmed')
            t.send('c','PERSONAL RECORD PREVIEW'); t.send('\x1b[F\x0c','Enter record')
            t.send('\n','Personal research recorded and saved')
            t.open_actions()
            statement, scope = '잡음 입력에서 지연이 늘어난다.', 'Measured hardware only.'
            t.send('\x1b[H'+'\x1b[B'*5+'\n','DRAFT · claim')
            t.send('\x1b[200~'+statement+'\x1b[201~\t'+scope+'\t\n','CLAIM LEVEL')
            t.send('\n','DRAFT · claim')
            t.send('\t\n','PARENT')
            t.send('\n','DRAFT · claim')
            t.send('\x13','YOUR ARGUMENT DRAFTS')
            for target,kind,reason in (('claim','supports','24 ms exceeds 20 ms.'),('thesis','qualifies','Only measured hardware is covered.')):
                t.send('l','DRAFT · scientific-edge')
                t.send('\x0f\x1b[H','WRITE A SCIENTIFIC CHANGE')
                t.send('\n','FROM / SOURCE'); t.send('\x1b[B\n','WRITE A SCIENTIFIC CHANGE')
                t.send('\x1b[B\n','TO / CLAIM')
                t.send(('\x1b[F' if target=='claim' else '\x1b[H')+'\n','WRITE A SCIENTIFIC CHANGE')
                t.send('\x1b[H'+'\x1b[B'*2+'\n','SCIENTIFIC RELATIONSHIP')
                t.send(('\x1b[F' if kind=='qualifies' else '\x1b[H')+'\n','WRITE A SCIENTIFIC CHANGE')
                t.send('\x1b[H'+'\x1b[B'*3+'\n','Ctrl+S returns')
                t.send('\x1b[200~'+reason+'\x1b[201~\x13','WRITE A SCIENTIFIC CHANGE')
                t.send('\x13','YOUR ARGUMENT DRAFTS')
            t.send('\x1b','ARGUMENT GRAPH'); t.open_actions(); t.send('\x1b[F\x1b[A\x1b[A\n','PERSONAL RECORD PREVIEW')
            t.send('G','PERSONAL COMPARISON'); t.send('\t\x0c','BEFORE'); t.send('\x1b','PERSONAL RECORD PREVIEW')
            t.send('\x1b[F\x0c','Enter record'); t.send('\n','Personal research recorded and saved')
            t.open_actions()
            t.send('\x1b[B'*8+'\n','DRAFT A RESULT')
            for i,value in ((0,'보정 후 지연은 23 ms였다.'),(6,'23'),(11,'Timer offset was 1 ms.')):
                t.send('\x1b[H'+'\x1b[B'*i+'\n','Ctrl+S keep')
                t.send('\x1b[200~'+value+'\x1b[201~\x13','Still unconfirmed')
            t.send('a','PERSONAL RECORD PREVIEW'); t.send('\x1b[F\x0c','Enter record')
            t.send('\n','Personal research recorded and saved')
            t.open_actions(); t.send('\x1b[F\x1b[A\n','NEXT RESEARCH QUESTION')
            t.send('\x1b[200~다른 장치에서도 재현되는가?\x1b[201~\x13','PERSONAL RECORD PREVIEW')
            t.resize(80,24); t.send('\x1b[F\x0c','Enter record')
            t.send('\n','Personal research recorded and saved'); t.close_app()
            t.launch('open','--directory',str(work)); t.expect('PERSONAL')
            t.expect('ARGUMENT GRAPH')
            t.send(',', 'VIEW SETTINGS')
            t.expect('+4 columns')
            t.send(chr(27))
            t.close_app()
        cache = json.loads((work/'ui-view.json').read_bytes())
        if cache['schema'] != 'claimbranch.graph-view/v2' or cache['workspace']['tree_adjust'] != 4:
            raise ValueError('Saved pane width missing')
        with PersonalProjectStore(work) as store:
            project=store.load(); saved=project.payload; view=project.work.history.view('main')
            if len(project.work.history.episodes())!=2: raise ValueError('Later question not retained')
            if [e['value'] for e in view['evidence'][0]['history']]!=['24','23']: raise ValueError('Correction history lost')
            if view['judgments'][0]['rationale']!='입력 이외의 조건을 고정했다.': raise ValueError('Original reason lost')
            claims = [r['body'] for r in view['changes'] if r['kind'] == 'claim']
            if not any(c['statement'] == statement and c['scope'] == scope for c in claims):
                raise ValueError('Direct claim editing lost the statement or scope')
            links=[r['body'] for r in view['changes'] if r['kind']=='scientific-edge']
            if len({r['source_id'] for r in links})!=1 or {r['edge_type'] for r in links}!={'supports','qualifies'}:
                raise ValueError('Shared evidence identity or relation meaning lost')
        original=(work/'personal.cbp').read_bytes()
        backup,export,restored=root/'backup',root/'export',root/'restored'
        for d in (backup,export,restored): d.mkdir(mode=0o700)
        command('backup','--directory',str(work),'--archive-directory',str(backup),'--json')
        command('export','--directory',str(work),'--archive-directory',str(export),'--json')
        command('restore','--directory',str(restored),'--archive-directory',str(backup),'--dry-run','--json')
        if list(restored.iterdir()): raise ValueError('Restore preview wrote work')
        command('restore','--directory',str(restored),'--archive-directory',str(backup),'--json')
        if (restored/'ui-view.json').exists():
            raise ValueError('Layout leaked into the research backup')
        with PersonalProjectStore(restored) as store:
            if store.load().payload!=saved: raise ValueError('Restored saved content differs')
        with PersonalProjectStore(work) as saved:
            if saved.load().work.history.schema_version != (4 if profile=='paper' else 3):
                raise ValueError('Saved profile does not match the requested smoke profile')
        if original!=(work/'personal.cbp').read_bytes() or source!=manuscript.read_bytes(): raise ValueError('Original changed')
        with Terminal() as t:
            t.resize(80,24); t.launch('open','--directory',str(restored)); t.expect('PERSONAL'); t.close_app()
    return ['personal-pty','personal-rescue']


if __name__=='__main__':
    print(json.dumps(run_personal_smoke()))

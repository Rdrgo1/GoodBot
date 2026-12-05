"""Interactive CLI for mode selection, approvals, and supervisor task commands."""

import fcntl
import json
from GoodBotBrain import think, clear_memory, memory_size, MODEL
from GoodBotSupervisor import Supervisor, load_assignment, MAX_ATTEMPTS
import GoodBotHands as hands


def main():
    """Hold the exclusive session lock while running the CLI."""
    # Single interactive process prevents another session from marking live tasks interrupted.
    lock_path=hands.LOG_DIR/'supervisor.lock'
    if lock_path.is_symlink():
        raise PermissionError('Unsafe lock path.')
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print('Another GoodBot session is active. Close it first.')
            return
        session()


def session():
    """Read CLI commands and dispatch them to chat or the task journal."""
    supervisor=Supervisor()
    supervisor.recover_interrupted()
    mode='FAST'
    permissions='ask'
    active=None
    print('GoodBot v0.1.0 — The People\'s Workforce\n/help for commands')
    while True:
        try:
            prompt=input(f'[{mode}] You: ').strip()
            if not prompt:
                continue
            command,_,arg=prompt.partition(' ')
            arg=arg.strip()
            if prompt.lower() in ('exit','/exit'):
                break
            if prompt=='/help':
                print('/fast | /agent | /engineer | /think | /readonly | /ask | /memory | /clear | /status | /exit\n/task assignments/file.txt | /resume [id] | /tasks | /progress [id]\nEngineer prompts and /task are journaled. Resume requires explicit administrator action.')
            elif prompt in ('/fast','/agent','/think','/engineer'):
                mode={'/fast':'FAST','/agent':'AGENT','/think':'AGENT','/engineer':'ENGINEER'}[prompt]
                print(f'{mode} mode enabled.')
            elif prompt=='/readonly':
                permissions='read_only'
                print('Read-only mode enabled.')
            elif prompt=='/ask':
                permissions='ask'
                print('Approval required for writes and execution.')
            elif prompt=='/memory':
                print(f'Stored messages: {memory_size()}')
            elif prompt=='/clear':
                clear_memory()
                print('Conversation memory cleared; task journal retained.')
            elif prompt=='/status':
                print(f'GoodBot v0.1.0 | {MODEL} | {mode} | Permissions: {permissions} | Task: {active}')
            elif command=='/task':
                objective=load_assignment(arg)
                active=supervisor.create(objective)
                mode='ENGINEER'
                print(f'Task #{active} created.')
                print('GoodBot:',supervisor.run(active,permissions))
            elif command=='/resume':
                task=supervisor.get(int(arg) if arg else active)
                if not task:
                    print('No task found.')
                    continue
                active=task['id']
                mode='ENGINEER'
                print('GoodBot:',supervisor.run(active,permissions))
            elif prompt=='/tasks':
                for task in supervisor.tasks():
                    print(f'#{task["id"]} {task["status"]} {task["attempts"]}/{MAX_ATTEMPTS} attempts | {task["objective"][:100]!r}')
            elif command=='/progress':
                task=supervisor.get(int(arg) if arg else active)
                if not task:
                    print('No task found.')
                    continue
                print(f'Task #{task["id"]} | {task["status"]} | {task["attempts"]}/{MAX_ATTEMPTS} attempts')
                print('Summary:',repr(task['summary']))
                for event in supervisor.recent(task['id']):
                    print(event['kind'],repr(json.loads(event['detail']))[:1500])
            elif prompt.startswith('/'):
                print('Unknown command. Try /help.')
            elif mode=='ENGINEER':
                active=supervisor.create(prompt)
                print(f'Task #{active} created.')
                print('GoodBot:',supervisor.run(active,permissions))
            else:
                print('GoodBot:',think(prompt,mode!='FAST',permissions,False))
        except EOFError:
            break
        except KeyboardInterrupt:
            print('\nInterrupted. Completed actions are not undone; task journal retained.')
        except Exception as error:
            print(f'Error: {error}')

if __name__=='__main__':
    main()

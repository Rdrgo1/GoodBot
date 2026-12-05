"""Publish tool schemas, enforce permissions, dispatch calls, and audit outcomes."""

import json
from pathlib import Path
from datetime import datetime
import GoodBotHands as hands
import GoodBotTerminal as terminal
import GoodBotCode as code

def make_tool(name, description, parameters):
    """Build the Ollama function schema for a registered tool."""
    props = {p: {'type':'string'} for p in parameters}
    if 'lines' in props:
        props['lines'] = {'type':'array','items':{'type':'string'},'description':'One array item per physical Python source line. Never encode line separators as literal backslash-n.'}
    return {'type':'function','function':{'name':name,'description':description,'parameters':{'type':'object','properties':props,'required':parameters,'additionalProperties':False}}}

TOOLS = [
    make_tool('create_folder','Create a workspace folder.',['path']),
    make_tool('create_file','Create a new non-Python text file. Use write_python for .py files.',['path','content']),
    make_tool('read_file','Read workspace text.',['path']),
    make_tool('append_file','Append non-Python text. Never use to repair Python.',['path','content']),
    make_tool('list_files','List workspace directory. Use . for root.',['path']),
    make_tool('write_python','Create or replace complete Python source after syntax validation. Existing source is backed up. Supply one string per physical line.',['path','lines']),
    make_tool('run_python','Run a Python file in the existing isolated headless sandbox; return actual exit code and output. Must terminate.',['path']),
]
TOOL_REGISTRY = {'create_folder':hands.create_folder,'create_file':hands.create_file,'read_file':hands.read_file,'append_file':hands.append_file,'list_files':hands.list_files,'write_python':code.write_python,'run_python':terminal.run_python}
TOOL_PARAMETERS = {t['function']['name']:set(t['function']['parameters']['required']) for t in TOOLS}
WRITE_TOOLS = {'create_folder','create_file','append_file','write_python'}
APPROVAL_TOOLS = WRITE_TOOLS | {'run_python'}

def audit(name,status,detail=''):
    """Append a structured permission or execution outcome to the audit log."""
    with (hands.LOG_DIR/'permissions.jsonl').open('a',encoding='utf-8') as f:
        f.write(json.dumps({'timestamp':datetime.now().isoformat(),'tool':name,'status':status,'detail':detail})+'\n')

class SchemaError(ValueError):
    """Signal a malformed tool request that can be corrected before execution."""
    pass


def schema_hint(name):
    """Return the argument schema for a known tool, or None."""
    for tool in TOOLS:
        if tool['function']['name']==name:
            return tool['function']['parameters']
    return None


def execute_tool(name, arguments, permission_mode='ask'):
    """Validate and authorize a tool call before returning its JSON outcome.

    Only known preflight errors return a recovery hint. A failure during
    execution may leave partial effects and requires review.
    """
    phase='validation'
    try:
        if name not in TOOL_REGISTRY or permission_mode not in {'ask','read_only'}:
            raise PermissionError('Unknown tool or permission mode.')
        if name in APPROVAL_TOOLS and permission_mode=='read_only':
            raise PermissionError('Read-only mode is active.')
        # Check any supplied path before offering a recoverable schema error.
        if isinstance(arguments,dict) and isinstance(arguments.get('path'),str):
            path=arguments['path']
            target=hands.safe_path(path)
            current=hands.WORKSPACE
            for part in Path(path).parts:
                current=current/part
                if current.is_symlink():
                    raise PermissionError('Symlink paths are not allowed.')
            if target.is_file() and target.stat().st_nlink != 1:
                raise PermissionError('Hard-linked files are not allowed.')
        if not isinstance(arguments,dict) or set(arguments)!=TOOL_PARAMETERS[name]:
            raise SchemaError('Unexpected or missing arguments.')
        if any(not isinstance(v,str) for k,v in arguments.items() if k!='lines'):
            raise SchemaError('Expected string arguments except lines, which must be an array.')
        target=hands.safe_path(arguments['path'])
        if name=='run_python' and target.suffix!='.py':
            raise PermissionError('Only Python files may be executed.')
        if name in {'read_file','append_file','run_python','list_files'} and not target.exists():
            raise FileNotFoundError('Workspace path missing. Inspect its parent with list_files.')
        if name=='create_file' and not target.parent.is_dir():
            raise FileNotFoundError('Parent directory missing. Create it first.')
        if name=='create_file' and target.exists():
            raise FileExistsError('File already exists. Read it and reuse it if appropriate; do not recreate it.')
        if name in {'create_file','append_file'} and target.suffix.lower()=='.py':
            raise code.SourceError('Use write_python with a complete array of source lines instead.')
        if name=='write_python':
            code.source_target(arguments['path'])
            code.source_bytes(arguments['lines'])
        print(f'\n[TOOL REQUEST] {name}\nArguments: {arguments!r}')
        if name in APPROVAL_TOOLS and input('Approve this action? [y/N]: ').strip().lower()!='y':
            raise PermissionError('Administrator denied action.')
        phase='operation'
        result=TOOL_REGISTRY[name](**arguments)
        phase='audit'
        if name=='run_python':
            report=json.loads(result)
            audit(name,'EXECUTED',json.dumps(report))
            print(f'[EXECUTION RESULT] {report!r}')
            if report.get('exit_code') != 0 and not report.get('stdout') and report.get('stderr','').lstrip().startswith(('bwrap:', 'prlimit:')):
                audit(name,'FAILED','Sandbox initialization or resource setup failed.')
                return json.dumps({'success':False,'error':'Sandbox setup failed; administrator review required.','recoverable':False,'result':report})
            return json.dumps({'success':True,'result':report})
        audit(name,'SUCCESS')
        print(f'[TOOL SUCCESS] {name}')
        return json.dumps({'success':True,'result':result[:16000]})
    except Exception as error:
        audit(name,'FAILED',str(error))
        print(f'[TOOL FAILED] {error}')
        recoverable=(phase=='validation' and isinstance(error,(SchemaError,code.SourceError,FileExistsError,FileNotFoundError)))
        # Only known harmless precondition errors are retried. I/O errors after
        # execution may mean a partial write and require administrator review.
        result={'success':False,'error':str(error),'recoverable':recoverable}
        if recoverable:
            result['expected_schema']=schema_hint(name)
            result['hint']='Inspect existing files when appropriate; correct the request, do not repeat it unchanged.'
        return json.dumps(result)

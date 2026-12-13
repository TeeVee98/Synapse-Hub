// SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
// SPDX-License-Identifier: MIT
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {execFile} = require('node:child_process');

const scripts = {lint:'lint/infer_linter.py',roi:'contrib/roi_history_analyzer.py',
  init:'core/init_config.py',lsp:'mcp/qa_lsp_server.py'};

function interpreter(api) {
  const setting = api.workspace.getConfiguration?.('synapse')?.get('pythonPath');
  return setting || (process.platform === 'win32' ? 'python' : 'python3');
}

class Runner {
  constructor(api,runtime,output) {
    this.api=api;
    this.runtime=runtime;
    this.output=output;
    this.children=new Set();
  }

  check(root) {
    if (!this.api.workspace.isTrusted) throw Error('Trust the workspace before running QA tools.');
    if (this.closed || !path.isAbsolute(root) ||
        (this.api.workspace.workspaceFolders && !this.api.workspace.workspaceFolders.some(f=>f.uri.fsPath===root))) {
      throw Error('Select a local workspace folder.');
    }
  }

  execute(root,bin,args,signal,stream=false) {
    this.check(root);
    return new Promise((resolve,reject)=>{
      const proc=execFile(bin,args,{cwd:root,shell:false,windowsHide:true,signal,
        env:{...process.env,SYNAPSE_OFFLINE:'1',NO_UPDATE_NOTIFIER:'1',GIT_TERMINAL_PROMPT:'0'},
        timeout:stream?300000:15000,maxBuffer:8*1024*1024,encoding:'utf8'},
        (err,stdout)=>{
          this.children.delete(proc);
          if (err && (err.killed || typeof err.code!=='number')) {
            reject(Error(err.code==='ENOENT'?'Tool unavailable. Check the configured Python or Hub CLI path.':
              'QA process stopped ('+(err.code || 'timeout')+').'));
          } else resolve({code:err?.code || 0,stdout});
        });
      this.children.add(proc);
      if (stream) for (const pipe of [proc.stdout,proc.stderr]) pipe.on('data',data=>this.output.append(data.toString()));
    });
  }

  async json(root,name,args,signal) {
    if (!Object.hasOwn(scripts,name)) throw Error('Unknown QA operation');
    const file=path.join(this.runtime,'tools',scripts[name]);
    const {code,stdout}=await this.execute(root,interpreter(this.api),['-I','-B',file,...args],signal);
    let data;
    try { data=JSON.parse(stdout); }
    catch { throw Error('Invalid '+name+' response. Check the local toolchain.'); }
    if (!data || typeof data!=='object' || Array.isArray(data)) throw Error('Expected a report object.');
    if (code===0 || (code===1 && ((name==='lint' && data.critical_defects>0) ||
        (name==='roi' && data.is_git_repo===false)))) return data;
    if (data.error_code==='CONFIG_ALREADY_EXISTS') throw Error('Configuration already exists.');
    if (data.error_code==='HUB_CWD_BLOCKED') throw Error('Choose a test project outside Synapse Hub.');
    throw Error(name+' failed with exit '+code);
  }

  cli() {
    const value=this.api.workspace.getConfiguration('synapse').get('cliCommand','agent-qa').trim();
    if (value==='npx @teevee98/synapse-hub' || value==='agent-qa' || value==='synapse-hub') {
      return [value.startsWith('npx')?'agent-qa':value];
    }
    if (path.isAbsolute(value) && fs.statSync(value).isFile()) return [value];
    const match=/^(python3?|node) "([^"]+)"$/.exec(value);
    if (match && path.isAbsolute(match[2])) return match.slice(1);
    throw Error('Use an installed agent-qa executable or an absolute path in synapse.cliCommand.');
  }

  async command(root,args) {
    const [bin,...prefix]=this.cli();
    this.output.show(true);
    const {code}=await this.execute(root,bin,[...prefix,...args],undefined,true);
    if (code) throw Error(args[0]+' exited with '+code+'. See Synapse Hub QA output.');
  }

  dispose() {
    this.closed=true;
    for (const child of this.children) if (child.pid > 0) child.kill();
  }
}
module.exports={Runner,interpreter};

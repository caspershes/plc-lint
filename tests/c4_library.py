import sys, pathlib, tempfile, shutil, json, subprocess
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import engine, mcp_server, c4_project
root=pathlib.Path(__file__).resolve().parents[1]
fx=next(p for p in (root/'tests/fixtures/c4',root/'examples/c4') if p.exists())
for name in ('MathKit','PumpKit'):
 r=engine.analyze_c4(str(fx/(name+'.fbslib')))
 assert r.pou_count and not r.findings
r=mcp_server.lint_file({'path':str(fx/'mixed.fbsws')})
assert len(r['projects'])==3
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d); p=d/'MathKit.fbslib';shutil.copytree(fx/'MathKit.fbslib',p)
 f=p/'Scaling/ClampIndex.fn.st';f.write_text(f.read_text().replace('LIMIT(0, iIndex, 4)','iIndex / 0'))
 r=engine.analyze_c4(str(p))
 assert any(x.rule=='div-by-zero' and x.line==5 for x in r.findings)
 w=d/'broken.fbsws';w.write_text(json.dumps({'projects':['MathKit.fbslib','Missing.fbslib']}))
 try: mcp_server.lint_file({'path':str(w)})
 except mcp_server.ToolError as e: assert 'Missing.fbslib' in str(e)
 else: raise AssertionError('missing member silently skipped')
 p=subprocess.run([sys.executable,str(root/'cli.py'),str(w),'--json'],capture_output=True,text=True)
 assert p.returncode and json.loads(p.stdout)==[]
with tempfile.TemporaryDirectory() as d:
 d=pathlib.Path(d); p=d/'PumpKit.fbslib';shutil.copytree(fx/'PumpKit.fbslib',p)
 method=p/'FB_Pump.fb.st^/Stop.meth.st'
 method.write_text("METHOD PUBLIC Stop\nVAR\n    iValue : INT;\nEND_VAR\niValue := 1 / 0;\nbRunning := FALSE;\nEND_METHOD\n")
 result=engine.analyze_c4(str(p))
 finding=next(x for x in result.findings if x.rule=='div-by-zero')
 assert finding.line==5
 response=mcp_server.lint_file({'path':str(p)})
 assert any(x['rule']=='div-by-zero' and x['line']==5 and 'Stop.meth.st' in x.get('source','') for x in response['findings'])
 run=subprocess.run([sys.executable,str(root/'cli.py'),str(p),'--json','--fail-on','high'],capture_output=True,text=True)
 assert run.returncode==1, run.stderr
 result=json.loads(run.stdout)
 assert len(result)==1
 assert any(x['rule']=='div-by-zero' and x['line']==5 and 'Stop.meth.st' in x.get('source','') for x in result[0]['findings'])
 # Unknown library objects must appear in coverage diagnostics.
 (p/'Unsupported.unknown').write_text('unrecognized source object')
 response=mcp_server.lint_file({'path':str(p)})
 assert 'Unsupported.unknown' in json.dumps(response)
print('LIBRARY OK')

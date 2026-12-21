"""Build the Windows Forms + Edge WebView2 client with the Windows C# compiler."""
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parent.parent
if __name__ == '__main__':
    output = root / 'client'
    output.mkdir(exist_ok=True)
    sdk = root / 'vendor' / 'webview2'
    for name in ('Microsoft.Web.WebView2.Core.dll', 'Microsoft.Web.WebView2.WinForms.dll', 'WebView2Loader.dll', 'LICENSE.txt'):
        if (sdk / name).exists():
            shutil.copy2(sdk / name, output / name)
    (root / 'desktop' / 'python-path.txt').write_text(sys.executable, encoding='utf-8')
    compiler = Path('C:/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe')
    command = [str(compiler), '/nologo', '/target:winexe', '/platform:x64', '/utf8output',
               '/win32manifest:'+str(root/'desktop/app.manifest'), '/out:' + str(output / 'Verity.exe'),
               '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll', '/reference:System.Web.Extensions.dll',
               '/reference:' + str(sdk / 'Microsoft.Web.WebView2.Core.dll'),
               '/reference:' + str(sdk / 'Microsoft.Web.WebView2.WinForms.dll')]
    if (root/'static/favicon.ico').exists(): command.append('/win32icon:'+str(root/'static/favicon.ico'))
    subprocess.run(command + [str(root/'desktop/Client.cs')],check=True,cwd=root)
    shutil.copy2(root/'desktop/app.config',output/'Verity.exe.config')
    print('Built client/Verity.exe')

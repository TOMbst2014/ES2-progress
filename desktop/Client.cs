using System;
using System.IO;
using System.Linq;
using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace VerityDesktop
{
    public class Client : Form
    {
        [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);
        private readonly string root;
        private readonly bool smoke;
        private readonly WebView2 view = new WebView2();
        private readonly Label loading = new Label();
        private readonly JavaScriptSerializer json = new JavaScriptSerializer();
        private Process backend;
        private string address;
        private bool ready;
        private bool closing;
        private int downloads;
        private StreamWriter errorLog;

        public Client(string projectRoot, bool smokeTest)
        {
            AutoScaleDimensions=new SizeF(96F,96F);
            AutoScaleMode=AutoScaleMode.Dpi;
            root = projectRoot;
            smoke = smokeTest;
            Text = ReadText("desktop.title", "见真 Verity · 桌面客户端");
            Width = 1440; Height = 960; MinimumSize = new Size(880, 620);
            StartPosition = FormStartPosition.CenterScreen;
            string icon = Path.Combine(root, "static", "favicon.ico");
            if (File.Exists(icon)) Icon = new Icon(icon);
            view.Dock = DockStyle.Fill;
            loading.Dock = DockStyle.Fill;
            loading.Text = "正在启动见真客户端…";
            loading.TextAlign = ContentAlignment.MiddleCenter;
            loading.Font = new Font("Microsoft YaHei", 14);
            loading.BackColor = Color.FromArgb(246,247,245);
            Controls.Add(view); Controls.Add(loading);
            var menus = new MenuStrip();
            var file = new ToolStripMenuItem("文件");
            file.DropDownItems.Add("打开项目目录", null, (s,e) => Process.Start("explorer.exe", Quote(root)));
            file.DropDownItems.Add("退出客户端", null, (s,e) => Close());
            var display = new ToolStripMenuItem("视图");
            var refresh = new ToolStripMenuItem("刷新界面", null, (s,e) => RefreshUi());
            refresh.ShortcutKeys = Keys.F5;
            display.DropDownItems.Add(refresh);
            display.DropDownItems.Add("放大", null, (s,e) => view.ZoomFactor = Math.Min(2, view.ZoomFactor + .1));
            display.DropDownItems.Add("缩小", null, (s,e) => view.ZoomFactor = Math.Max(.6, view.ZoomFactor - .1));
            display.DropDownItems.Add("恢复原始大小", null, (s,e) => view.ZoomFactor = 1);
            var help = new ToolStripMenuItem("帮助");
            help.DropDownItems.Add("界面文字修改指南", null, (s,e) => Process.Start("notepad.exe", Quote(Path.Combine(root,"docs","界面文字修改指南.md"))));
            help.DropDownItems.Add("关于见真", null, (s,e) => MessageBox.Show(this, "见真 Verity 桌面客户端\n\n与 Web 版共用 static/ 界面、模型配置和历史数据库。\n修改文字后按 F5 刷新。", "关于见真"));
            menus.Items.AddRange(new ToolStripItem[] {file, display, help});
            menus.Dock = DockStyle.Top;
            Controls.Add(menus);
            MainMenuStrip = menus;
            Shown += async (s,e) => await StartClient();
            FormClosing += OnClientClosing;
            FormClosed += (s,e) => StopBackend();
        }

        private static string Quote(string text) { return "\"" + text.Replace("\"", "") + "\""; }
        private string ReadText(string key, string fallback)
        {
            try {
                var copy = json.Deserialize<System.Collections.Generic.Dictionary<string,string>>(File.ReadAllText(Path.Combine(root,"static","ui-text.json")));
                return copy.ContainsKey(key) ? copy[key] : fallback;
            } catch { return fallback; }
        }
        private void RefreshUi()
        {
            Text = ReadText("desktop.title", "见真 Verity · 桌面客户端");
            if (ready) view.Reload();
        }
        private string PythonPath()
        {
            string variable = Environment.GetEnvironmentVariable("VERITY_PYTHON");
            if (!String.IsNullOrEmpty(variable) && File.Exists(variable)) return variable;
            string config = Path.Combine(root,"desktop","python-path.txt");
            if (File.Exists(config)) {
                string path = File.ReadAllText(config).Trim();
                if (File.Exists(path)) return path;
            }
            return "python.exe";
        }
        private async Task StartClient()
        {
            try {
                Directory.CreateDirectory(Path.Combine(root,"data"));
                errorLog = new StreamWriter(Path.Combine(root,"data","desktop.log"), true) {AutoFlush = true};
                var info = new ProcessStartInfo(PythonPath(), "-u " + Quote(Path.Combine(root,"desktop_service.py"))) {
                    WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, RedirectStandardError = true, RedirectStandardInput = true
                };
                backend = new Process { StartInfo = info, EnableRaisingEvents = true };
                backend.ErrorDataReceived += (s,e) => { if(e.Data != null) { lock(errorLog) errorLog.WriteLine(e.Data); } };
                backend.Start(); backend.BeginErrorReadLine();
                Task<string> firstLine = backend.StandardOutput.ReadLineAsync();
                if (await Task.WhenAny(firstLine, Task.Delay(20000)) != firstLine) throw new Exception("本地服务启动超时。");
                address = await firstLine;
                Uri service;
                if (!Uri.TryCreate(address, UriKind.Absolute, out service) || service.Scheme != "http" || service.Host != "127.0.0.1")
                    throw new Exception("本地服务未返回有效地址，请查看 data/desktop.log。");
                var options = new CoreWebView2EnvironmentOptions();
                var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(root,"data","webview2-profile"), options);
                await view.EnsureCoreWebView2Async(environment);
                view.CoreWebView2.Settings.IsStatusBarEnabled = false;
                view.CoreWebView2.Settings.AreDevToolsEnabled = !smoke;
                view.CoreWebView2.Settings.IsWebMessageEnabled = false;
                view.CoreWebView2.NewWindowRequested += (s,e) => { e.Handled = true; OpenExternal(e.Uri); };
                view.CoreWebView2.NavigationStarting += (s,e) => {
                    Uri url;
                    if (!Uri.TryCreate(e.Uri, UriKind.Absolute, out url)) { e.Cancel=true; return; }
                    if (url.Scheme=="http" && url.Host==service.Host && url.Port==service.Port) return;
                    e.Cancel=true; OpenExternal(e.Uri);
                };
                view.CoreWebView2.PermissionRequested += (s,e) => e.State = CoreWebView2PermissionState.Deny;
                view.CoreWebView2.DownloadStarting += Download;
                view.CoreWebView2.ProcessFailed += (s,e) => {
                    if (!closing) MessageBox.Show(this,"页面进程异常，请按 F5 刷新界面。", "界面加载异常");
                };
                view.CoreWebView2.NavigationCompleted += async (s,e) => {
                    if (!e.IsSuccess) return;
                    ready = true; loading.Visible = false;
                    if (smoke) await SmokeTest();
                };
                view.Source = service;
            } catch (Exception e) {
                File.AppendAllText(Path.Combine(root,"data","desktop.log"), e.ToString()+Environment.NewLine);
                if(smoke) {
                    File.WriteAllText(Path.Combine(root,"artifacts","client-smoke-error.txt"),e.ToString());
                    Environment.ExitCode=1;
                } else MessageBox.Show(this,"客户端启动失败："+e.Message+"\n\n请确认已安装 Microsoft Edge WebView2 Runtime 和 Python。", "见真客户端");
                closing=true; Close();
            }
        }
        private void OpenExternal(string value)
        {
            Uri url;
            if (!Uri.TryCreate(value, UriKind.Absolute, out url) || (url.Scheme!="https" && url.Scheme!="http")) return;
            if (smoke) { File.WriteAllText(Path.Combine(root,"artifacts","native-external-url.txt"), value); return; }
            string edge = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),"Microsoft","Edge","Application","msedge.exe");
            if (!File.Exists(edge)) edge=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),"Microsoft","Edge","Application","msedge.exe");
            try { Process.Start(new ProcessStartInfo(edge,"--new-window "+Quote(value)) {UseShellExecute=true}); }
            catch(Exception e) { MessageBox.Show(this,e.Message,"无法打开 Edge"); }
        }
        private void Download(object sender, CoreWebView2DownloadStartingEventArgs e)
        {
            string target;
            if(smoke) target=Path.Combine(root,"artifacts","native-export.txt");
            else {
                using(var dialog = new SaveFileDialog()) {
                    dialog.Title="保存核查报告";
                    dialog.FileName=Path.GetFileName(e.ResultFilePath);
                    dialog.Filter="分析报告 (*.txt;*.docx)|*.txt;*.docx|所有文件 (*.*)|*.*";
                    if(dialog.ShowDialog(this)!=DialogResult.OK) {e.Cancel=true; e.Handled=true; return;}
                    target=dialog.FileName;
                }
            }
            e.ResultFilePath=target; e.Handled=true; downloads++;
            bool finished=false;
            e.DownloadOperation.StateChanged += (s,eventArgs) => {
                var operation=(CoreWebView2DownloadOperation)s;
                if (!finished && operation.State!=CoreWebView2DownloadState.InProgress) {
                    finished=true; downloads--;
                    if(operation.State==CoreWebView2DownloadState.Interrupted && !closing && !smoke)
                        MessageBox.Show(this,"下载未完成："+operation.InterruptReason,"下载失败");
                }
            };
        }
        private async void OnClientClosing(object sender, FormClosingEventArgs e)
        {
            if (closing || !ready) return;
            e.Cancel=true;
            try {
                string busy = await view.CoreWebView2.ExecuteScriptAsync("typeof state !== 'undefined' && state.busy");
                if ((busy=="true" || downloads>0) && MessageBox.Show(this,"关闭客户端会中止当前核查或下载，确定退出？","任务仍在进行",MessageBoxButtons.YesNo)!=DialogResult.Yes) return;
            } catch { }
            closing=true; Close();
        }
        private void StopBackend()
        {
            try { if(backend!=null && !backend.HasExited) {backend.StandardInput.WriteLine("stop"); backend.StandardInput.Close(); if(!backend.WaitForExit(3000)) backend.Kill();} } catch { }
            view.Dispose();
            if(errorLog!=null) errorLog.Dispose();
        }
        private async Task Require(string expression)
        {
            for(int i=0;i<100;i++) {
                if(await view.CoreWebView2.ExecuteScriptAsync(expression)=="true") return;
                await Task.Delay(100);
            }
            File.WriteAllText(Path.Combine(root,"artifacts","client-smoke-page.txt"), await view.CoreWebView2.ExecuteScriptAsync("document.body.innerText"));
            throw new Exception("客户端验证失败："+expression);
        }
        private async Task SmokeTest()
        {
            try {
                await Require("!!document.querySelector('#claim-input')");
                await Require("document.querySelectorAll('[data-action=example],#mode-select').length===0");
                await view.CoreWebView2.ExecuteScriptAsync("document.querySelector('[data-page=settings]').click()");
                await Require("document.querySelectorAll('.settings-model').length===4");
                await view.CoreWebView2.ExecuteScriptAsync("document.querySelector('[data-page=workspace]').click()");
                await Require("!!document.querySelector('#claim-input')");
                using(var stream=File.Create(Path.Combine(root,"artifacts","native-client.png")))
                    await view.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
                File.WriteAllText(Path.Combine(root,"artifacts","client-smoke.json"),json.Serialize(new {passed=true,address=address,backend_pid=backend.Id,dpi=DeviceDpi,title=await view.CoreWebView2.ExecuteScriptAsync("document.querySelector('.intro h1').textContent")}));
            } catch(Exception e) {
                Environment.ExitCode=1;
                File.WriteAllText(Path.Combine(root,"artifacts","client-smoke-error.txt"), e.ToString());
            }
            closing=true; Close();
        }
        [STAThread]
        public static void Main(string[] args)
        {
            try { SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch { }
            Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
            string folder=AppDomain.CurrentDomain.BaseDirectory;
            for(int i=0;i<5 && !File.Exists(Path.Combine(folder,"desktop_service.py"));i++) {
                var parent=Directory.GetParent(folder.TrimEnd(Path.DirectorySeparatorChar));
                if(parent==null) break; folder=parent.FullName;
            }
            if(!File.Exists(Path.Combine(folder,"desktop_service.py"))) {MessageBox.Show("未找到项目目录，请保留完整项目后重新启动。","见真客户端");return;}
            Directory.CreateDirectory(Path.Combine(folder,"artifacts"));
            Application.Run(new Client(folder,args.Contains("--smoke-test")));
        }
    }
}

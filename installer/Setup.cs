using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

/* 版本号由打包脚本替换：__VER__ = 3.87 形式，__AVER__ = 3.87.0.0 形式，勿手改 */
[assembly: AssemblyTitle("流云族谱 V__VER__ 安装程序")]
[assembly: AssemblyProduct("流云族谱")]
[assembly: AssemblyDescription("流云族谱 V__VER__ 安装程序")]
[assembly: AssemblyCompany("流云族谱")]
[assembly: AssemblyCopyright("流云族谱")]
[assembly: AssemblyVersion("__AVER__")]
[assembly: AssemblyFileVersion("__AVER__")]

namespace LyzpSetup
{
    static class AppConst
    {
        public const string AppName = "流云族谱";
        public const string Ver = "__VER__";
        public const string AppExe = "流云族谱.exe";
        public const string IconName = "流云族谱.ico";
        public const string HtmlName = "流云族谱.html";
        public const string UninstName = "卸载流云族谱.exe";
        /* 声音视频用系统默认播放器打开：安装时注册 lyzpmedia 协议，由这个小程序转发 */
        public const string MediaExe = "流云媒体.exe";
        public const string MediaProtocol = "lyzpmedia";
        public const string Guid = "LyzpFamilyTree";
        public const string DefaultDir = @"D:\liuyunsoft\lyzp";
        public const string PayloadRes = "payload.bin";
    }

    /* payload.bin 格式：'LYP1' + int32 条目数 + 每条目（int16 名长, UTF8 名, int32 原始长, int32 压缩长, deflate 数据） */
    static class Payload
    {
        public static List<string> ExtractAll(Stream src, string destDir, Action<string> log)
        {
            var names = new List<string>();
            var br = new BinaryReader(src, Encoding.UTF8);
            var magic = Encoding.ASCII.GetString(br.ReadBytes(4));
            if (magic != "LYP1") throw new InvalidDataException("安装包载荷损坏（魔数不符）");
            int count = br.ReadInt32();
            for (int i = 0; i < count; i++)
            {
                int nameLen = br.ReadInt16();
                string name = Encoding.UTF8.GetString(br.ReadBytes(nameLen));
                int rawLen = br.ReadInt32();
                int compLen = br.ReadInt32();
                byte[] comp = br.ReadBytes(compLen);
                byte[] raw = new byte[rawLen];
                using (var ms = new MemoryStream(comp))
                using (var ds = new DeflateStream(ms, CompressionMode.Decompress))
                {
                    int off = 0;
                    while (off < rawLen)
                    {
                        int n = ds.Read(raw, off, rawLen - off);
                        if (n <= 0) break;
                        off += n;
                    }
                    if (off != rawLen) throw new InvalidDataException("安装包载荷解压不完整：" + name);
                }
                string target = Path.Combine(destDir, name.Replace('/', Path.DirectorySeparatorChar));
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                File.WriteAllBytes(target, raw);
                names.Add(name);
                if (log != null) log("写入 " + name);
            }
            return names;
        }
    }

    static class Sys
    {
        public static string SelfPath { get { return Application.ExecutablePath; } }

        public static void CreateShortcut(string lnkPath, string target, string iconPath, string desc)
        {
            Type t = Type.GetTypeFromProgID("WScript.Shell");
            object sh = Activator.CreateInstance(t);
            object lnk = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, sh, new object[] { lnkPath });
            Type lt = lnk.GetType();
            lt.InvokeMember("TargetPath", BindingFlags.SetProperty, null, lnk, new object[] { target });
            lt.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, lnk, new object[] { Path.GetDirectoryName(target) });
            lt.InvokeMember("IconLocation", BindingFlags.SetProperty, null, lnk, new object[] { iconPath + ",0" });
            lt.InvokeMember("Description", BindingFlags.SetProperty, null, lnk, new object[] { desc });
            lt.InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
            if (Marshal.IsComObject(lnk)) Marshal.ReleaseComObject(lnk);
            if (Marshal.IsComObject(sh)) Marshal.ReleaseComObject(sh);
        }

        public static void DeleteShortcut(string lnkPath)
        {
            try { if (File.Exists(lnkPath)) File.Delete(lnkPath); } catch { }
        }

        public static void TryDeleteDir(string dir)
        {
            try { if (Directory.Exists(dir)) Directory.Delete(dir, true); } catch { }
        }

        public static void TryDeleteDirIfEmpty(string dir)
        {
            try { if (Directory.Exists(dir) && Directory.GetFileSystemEntries(dir).Length == 0) Directory.Delete(dir, false); } catch { }
        }

        public static void TryDeleteFile(string f)
        {
            try { if (File.Exists(f)) File.Delete(f); } catch { }
        }

        public static void DeleteSelfLater(string dir)
        {
            string self = SelfPath;
            string cmd = string.Format("/c ping 127.0.0.1 -n 3 >nul & del /f /q \"{0}\"", self);
            if (!string.IsNullOrEmpty(dir)) cmd += string.Format(" & rmdir \"{0}\" 2>nul", dir);
            var psi = new ProcessStartInfo("cmd.exe", cmd);
            psi.CreateNoWindow = true;
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            psi.UseShellExecute = false;
            Process.Start(psi);
        }

        public static void WriteUninstallInfo(string dir)
        {
            using (var k = Registry.CurrentUser.CreateSubKey(@"Software\流云族谱"))
                if (k != null) k.SetValue("InstallDir", dir);
            using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + AppConst.Guid))
            {
                if (k == null) return;
                k.SetValue("DisplayName", AppConst.AppName + " V" + AppConst.Ver);
                k.SetValue("DisplayVersion", AppConst.Ver);
                k.SetValue("Publisher", AppConst.AppName);
                k.SetValue("DisplayIcon", Path.Combine(dir, AppConst.IconName));
                k.SetValue("InstallLocation", dir);
                k.SetValue("UninstallString", "\"" + Path.Combine(dir, AppConst.UninstName) + "\"");
                k.SetValue("QuietUninstallString", "\"" + Path.Combine(dir, AppConst.UninstName) + "\" /S");
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }

        public static void ClearRegistry()
        {
            try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + AppConst.Guid, false); } catch { }
            try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\流云族谱", false); } catch { }
            try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\" + AppConst.MediaProtocol, false); } catch { }
        }

        /* 注册 lyzpmedia 协议：网页点「播放」→ Windows 调起 流云媒体.exe → 系统默认播放器打开 */
        public static void RegisterMediaProtocol(string dir)
        {
            string exe = Path.Combine(dir, AppConst.MediaExe);
            if (!File.Exists(exe)) return;
            using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Classes\" + AppConst.MediaProtocol))
            {
                if (k == null) return;
                k.SetValue("", "URL:流云族谱媒体");
                k.SetValue("URL Protocol", "");
                using (var ic = k.CreateSubKey("DefaultIcon"))
                    if (ic != null) ic.SetValue("", "\"" + exe + "\",0");
                using (var cmd = k.CreateSubKey(@"shell\open\command"))
                    if (cmd != null) cmd.SetValue("", "\"" + exe + "\" \"%1\"");
            }
            /* 页面据此判断「能交给系统播放器」，写在 bak 里，随程序目录一起走 */
            try
            {
                string bak = Path.Combine(dir, "bak");
                Directory.CreateDirectory(bak);
                File.WriteAllText(Path.Combine(bak, "media-helper.json"),
                    "{\"protocol\":\"" + AppConst.MediaProtocol + "\",\"ver\":1}", new UTF8Encoding(false));
            }
            catch { }
        }
    }

    class SetupForm : Form
    {
        readonly string[] args;
        int page;
        string installDir = AppConst.DefaultDir;
        bool desktopShortcut = true, startMenuShortcut = true, runAfter = false, confirmed = false;

        Panel body, foot;
        Label title, subtitle, status;
        ProgressBar bar;
        TextBox logBox, dirBox;
        CheckBox cbDesktop, cbStartMenu, cbConfirm, cbRun;
        Button btnBack, btnNext, btnCancel;
        Panel[] pages;
        string[] titles = {
            "欢迎安装 流云族谱 V" + AppConst.Ver,
            "附加选项",
            "选择安装位置",
            "确认安装",
            "正在安装",
            "安装完成"
        };

        public SetupForm(string[] argv)
        {
            args = argv;
            Text = AppConst.AppName + " V" + AppConst.Ver + " 安装程序";
            ClientSize = new Size(620, 408);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            AutoScaleMode = AutoScaleMode.Dpi;
            Font = UiFont();
            BackColor = Color.FromArgb(247, 242, 231);
            BuildUi();
            ShowPage(0);
        }

        static Font UiFont()
        {
            try { return new Font("Microsoft YaHei UI", 9F); }
            catch { return SystemFonts.MessageBoxFont; }
        }

        void BuildUi()
        {
            var head = new Panel { Dock = DockStyle.Top, Height = 64, BackColor = Color.FromArgb(78, 26, 19) };
            title = new Label { Text = "", ForeColor = Color.White, Font = new Font(UiFont().FontFamily, 13F, FontStyle.Bold), AutoSize = true, Left = 20, Top = 12 };
            subtitle = new Label { Text = "", ForeColor = Color.FromArgb(240, 203, 187), AutoSize = true, Left = 21, Top = 40 };
            head.Controls.Add(title); head.Controls.Add(subtitle);
            Controls.Add(head);

            body = new Panel { Dock = DockStyle.Fill, Padding = new Padding(20, 14, 20, 8) };
            Controls.Add(body);
            body.BringToFront();

            foot = new Panel { Dock = DockStyle.Bottom, Height = 56, BackColor = Color.FromArgb(240, 231, 219) };
            btnBack = MakeButton("上一步");
            btnNext = MakeButton("下一步");
            btnCancel = MakeButton("取消");
            btnBack.Click += (s, e) => ShowPage(page - 1);
            btnNext.Click += (s, e) => OnNext();
            btnCancel.Click += (s, e) => { if (page == 4) { MessageBox.Show("安装正在进行，请稍候。", Text, MessageBoxButtons.OK, MessageBoxIcon.Information); return; } Close(); };
            foot.Controls.Add(btnBack); foot.Controls.Add(btnNext); foot.Controls.Add(btnCancel);
            foot.Resize += (s, e) => LayoutFoot();
            Controls.Add(foot);

            pages = new Panel[6];
            for (int i = 0; i < 6; i++) pages[i] = new Panel { Dock = DockStyle.Fill, Visible = false };
            foreach (var p in pages) body.Controls.Add(p);

            /* 0 欢迎 */
            pages[0].Controls.Add(new Label
            {
                Dock = DockStyle.Fill,
                Text = "本安装向导将分步完成：选择附加选项、指定安装位置、核对安装信息、写入程序文件。\r\n\r\n"
                     + "每一步都需要您点击“下一步”确认；在写入文件前，还必须勾选确认项才能继续。\r\n\r\n"
                     + "安装包不含浏览器运行环境和任何族谱数据。V3.00 起族谱数据保存在安装目录 bak\\liuyunpu.db（SQLite 数据库）；从旧版升级时，首次启动会自动把上一版浏览器里的族谱搬进该数据库，原数据只读取不删除。升级安装不会删除 bak 目录。\r\n\r\n"
                     + "字体使用 Windows 自带宋体、微软雅黑、楷体、仿宋、隶书、华文行楷，安装包不再携带字体文件。",
                Font = new Font(UiFont().FontFamily, 10F),
                Padding = new Padding(4, 10, 4, 4)
            });

            /* 1 附加选项 */
            cbDesktop = new CheckBox { Text = "在桌面创建“流云族谱”快捷方式", Checked = true, AutoSize = true, Left = 10, Top = 20 };
            cbStartMenu = new CheckBox { Text = "在开始菜单创建“流云族谱”快捷方式", Checked = true, AutoSize = true, Left = 10, Top = 54 };
            pages[1].Controls.Add(new Label { Text = "安装内容：流云族谱主程序、图标与卸载程序（必需）。", AutoSize = true, Left = 10, Top = 100, ForeColor = Color.FromArgb(122, 112, 96) });
            pages[1].Controls.Add(cbDesktop); pages[1].Controls.Add(cbStartMenu);

            /* 2 安装位置 */
            pages[2].Controls.Add(new Label
            {
                Text = "请选择流云族谱的安装位置。默认安装到 " + AppConst.DefaultDir + "，也可以点击“浏览”选择其他文件夹。",
                AutoSize = false, Left = 6, Top = 10, Width = 560, Height = 44
            });
            pages[2].Controls.Add(new Label { Text = "安装位置", AutoSize = true, Left = 6, Top = 62, ForeColor = Color.FromArgb(122, 112, 96) });
            dirBox = new TextBox { Left = 6, Top = 84, Width = 470, Text = installDir };
            var btnBrowse = new Button { Text = "浏览…", Left = 484, Top = 82, Width = 76, Height = 26 };
            btnBrowse.Click += (s, e) =>
            {
                using (var d = new FolderBrowserDialog())
                {
                    d.Description = "选择流云族谱的安装位置";
                    d.SelectedPath = SafeDir(dirBox.Text);
                    if (d.ShowDialog(this) == DialogResult.OK) dirBox.Text = d.SelectedPath;
                }
            };
            pages[2].Controls.Add(dirBox); pages[2].Controls.Add(btnBrowse);
            pages[2].Controls.Add(new Label { Text = "升级安装只替换程序文件，不会删除 bak 内的系统设置与备份。", AutoSize = true, Left = 6, Top = 122, ForeColor = Color.FromArgb(122, 112, 96) });

            /* 3 确认 */
            pages[3].Controls.Add(new Label
            {
                Text = "即将安装 " + AppConst.AppName + " V" + AppConst.Ver + "。请最后核对以下信息：",
                AutoSize = false, Left = 6, Top = 8, Width = 560, Height = 24
            });
            status = new Label { AutoSize = false, Left = 6, Top = 36, Width = 560, Height = 120, Text = "" };
            pages[3].Controls.Add(status);
            cbConfirm = new CheckBox
            {
                Text = "我已核对安装位置和附加选项，同意开始安装",
                AutoSize = true, Left = 6, Top = 176
            };
            cbConfirm.CheckedChanged += (s, e) =>
            {
                confirmed = cbConfirm.Checked;
                if (btnNext != null) btnNext.Enabled = cbConfirm.Checked;
            };
            pages[3].Controls.Add(cbConfirm);

            /* 4 进度 */
            pages[4].Controls.Add(new Label { Text = "正在写入程序文件，请勿关闭窗口。", AutoSize = true, Left = 6, Top = 8 });
            bar = new ProgressBar { Left = 6, Top = 34, Width = 560, Height = 18, Minimum = 0, Maximum = 100 };
            logBox = new TextBox { Left = 6, Top = 62, Width = 560, Height = 150, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, BackColor = Color.White, Font = new Font("Microsoft YaHei UI", 8.5F) };
            pages[4].Controls.Add(bar); pages[4].Controls.Add(logBox);

            /* 5 完成 */
            pages[5].Controls.Add(new Label
            {
                AutoSize = false, Left = 6, Top = 6, Width = 566, Height = 190,
                Text = "安装已完成，您已逐项确认安装选项、安装位置和最终安装信息。\r\n\r\n"
                     + "安装目录：" + AppConst.DefaultDir + "\r\n"
                     + "系统设置与备份：安装目录下的 bak\r\n"
                     + "快捷方式按您在“附加选项”中的选择创建。\r\n"
                     + "首次启动会调用系统已安装的 Edge 或 Chrome，不随包携带浏览器。\r\n"
                     + "安装包不包含任何族谱数据，首次使用为空谱；升级或卸载都不会删除 bak 内的设置与备份。",
                Font = new Font(UiFont().FontFamily, 9.5F)
            });
            cbRun = new CheckBox { Text = "安装完成后启动 流云族谱 V" + AppConst.Ver, AutoSize = true, Left = 6, Top = 200 };
            pages[5].Controls.Add(cbRun);
        }

        Button MakeButton(string text)
        {
            return new Button { Text = text, Width = 96, Height = 30, UseVisualStyleBackColor = true };
        }

        void LayoutFoot()
        {
            if (foot == null || btnCancel == null) return;
            int y = Math.Max(0, foot.Height - 12 - btnCancel.Height);
            btnCancel.Left = Math.Max(0, foot.Width - 12 - btnCancel.Width);
            btnCancel.Top = y;
            btnNext.Left = Math.Max(0, btnCancel.Left - 12 - btnNext.Width);
            btnNext.Top = y;
            btnBack.Left = Math.Max(0, btnNext.Left - 12 - btnBack.Width);
            btnBack.Top = y;
        }

        static string SafeDir(string s)
        {
            s = (s ?? "").Trim().TrimEnd('\\');
            return s.Length == 0 ? AppConst.DefaultDir : s;
        }

        void ShowPage(int n)
        {
            if (n < 0 || n > 5) return;
            page = n;
            for (int i = 0; i < 6; i++) pages[i].Visible = (i == n);
            title.Text = titles[n];
            subtitle.Text = n == 0 ? "分步确认安装，共 4 步 + 写入文件" : "第 " + Math.Min(n + 1, 4) + " 步 / 共 4 步";
            btnBack.Visible = (n >= 1 && n <= 3);
            btnCancel.Visible = (n <= 3);
            btnNext.Visible = (n <= 5);
            if (n == 3) { btnNext.Text = "开始安装"; btnNext.Enabled = cbConfirm.Checked; FillConfirm(); }
            else if (n == 4) { btnNext.Text = "安装中…"; btnNext.Enabled = false; }
            else if (n == 5) { btnNext.Text = "完成"; btnNext.Enabled = true; }
            else { btnNext.Text = "下一步"; btnNext.Enabled = true; }
            if (n == 2) dirBox.Text = installDir;
            if (n == 5)
            {
                var lb = (Label)pages[5].Controls[0];
                lb.Text = lb.Text.Replace(AppConst.DefaultDir, installDir);
            }
        }

        void FillConfirm()
        {
            string sc = "快捷方式：";
            if (desktopShortcut) sc += " 桌面";
            if (startMenuShortcut) sc += " 开始菜单";
            if (!desktopShortcut && !startMenuShortcut) sc += " 不创建";
            status.Text = "安装位置：" + installDir + "\r\n" + sc + "\r\n"
                + "安装完成后默认不自动启动，可在最后一页勾选启动。\r\n"
                + "升级安装只替换程序文件，不会删除 bak 内的设置与备份。";
        }

        void OnNext()
        {
            if (page == 1) { desktopShortcut = cbDesktop.Checked; startMenuShortcut = cbStartMenu.Checked; }
            if (page == 2)
            {
                installDir = SafeDir(dirBox.Text);
                if (installDir.Length < 3 || installDir.IndexOfAny(Path.GetInvalidPathChars()) >= 0 || !Path.IsPathRooted(installDir))
                {
                    MessageBox.Show("安装位置无效，请选择完整的文件夹路径。", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
            }
            if (page == 3)
            {
                if (!cbConfirm.Checked)
                {
                    MessageBox.Show("请先勾选“我已核对安装位置和附加选项，同意开始安装”，再点击“开始安装”。", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                ShowPage(4);
                StartInstall();
                return;
            }
            if (page == 5) { Close(); return; }
            ShowPage(page + 1);
        }

        void Log(string s)
        {
            if (InvokeRequired) { BeginInvoke((Action<string>)Log, s); return; }
            if (logBox != null) { logBox.AppendText(s + "\r\n"); }
        }

        void SetProgress(int v)
        {
            if (InvokeRequired) { BeginInvoke((Action<int>)SetProgress, v); return; }
            bar.Value = Math.Max(0, Math.Min(100, v));
        }

        void StartInstall()
        {
            var t = new Thread(() =>
            {
                string err = null;
                try { DoInstall(Log, SetProgress); }
                catch (Exception ex) { err = ex.Message; }
                if (InvokeRequired) BeginInvoke((Action)(() => FinishInstall(err)));
                else FinishInstall(err);
            });
            t.IsBackground = true;
            t.SetApartmentState(ApartmentState.STA);
            t.Start();
        }

        void FinishInstall(string err)
        {
            if (err != null)
            {
                MessageBox.Show("安装失败：" + err + "\r\n\r\n已写入的文件可以删除后重试。", Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
                ShowPage(0);
                return;
            }
            SetProgress(100);
            Log("安装完成。");
            ShowPage(5);
        }

        void DoInstall(Action<string> log, Action<int> progress)
        {
            if (log == null) log = delegate(string s) { };
            if (progress == null) progress = delegate(int v) { };
            string dir = installDir;
            Directory.CreateDirectory(dir);
            progress(6);
            log("安装位置：" + dir);

            /* 升级前先请运行中的程序退出，否则 exe 被占用会写入失败 */
            foreach (string pn in new[] { AppConst.AppName, "流云媒体" })
            {
                try
                {
                    foreach (var pr in Process.GetProcessesByName(pn))
                    {
                        try
                        {
                            pr.CloseMainWindow();
                            if (!pr.WaitForExit(3000)) pr.Kill();
                            pr.WaitForExit(3000);
                            log("已关闭正在运行的 " + pn + ".exe");
                        }
                        catch { }
                    }
                }
                catch { }
            }
            Thread.Sleep(300);

            /* 升级清理：旧版随包浏览器与 V2.38 之前的随包字体 */
            foreach (var sub in new[] { "runtime", "fonts" })
            {
                string p = Path.Combine(dir, sub);
                if (Directory.Exists(p)) { Sys.TryDeleteDir(p); log("清理旧版目录 " + sub + "\\"); }
            }
            progress(12);

            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(AppConst.PayloadRes))
            {
                if (s == null) throw new InvalidOperationException("安装包缺少程序载荷，文件可能已损坏。");
                log("写入程序文件…");
                Payload.ExtractAll(s, dir, log);
            }
            progress(72);

            foreach (var d in new[] { "photos", "sound", "video", "bak", Path.Combine("bak", "UserData"), Path.Combine("bak", "备份") })
                Directory.CreateDirectory(Path.Combine(dir, d));
            log("建立数据目录 photos\\ sound\\ video\\ bak\\");

            /* 卸载程序 = 安装包自身副本 */
            string uninst = Path.Combine(dir, AppConst.UninstName);
            File.Copy(Sys.SelfPath, uninst, true);
            log("写入卸载程序 " + AppConst.UninstName);

            if (desktopShortcut)
            {
                Sys.CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppConst.AppName + ".lnk"),
                    Path.Combine(dir, AppConst.AppExe), Path.Combine(dir, AppConst.IconName), AppConst.AppName + " V" + AppConst.Ver);
                log("创建桌面快捷方式");
            }
            else Sys.DeleteShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppConst.AppName + ".lnk"));

            if (startMenuShortcut)
            {
                Sys.CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppConst.AppName + ".lnk"),
                    Path.Combine(dir, AppConst.AppExe), Path.Combine(dir, AppConst.IconName), AppConst.AppName + " V" + AppConst.Ver);
                log("创建开始菜单快捷方式");
            }
            else Sys.DeleteShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppConst.AppName + ".lnk"));

            Sys.WriteUninstallInfo(dir);
            log("写入卸载信息（当前用户）");
            try { Sys.RegisterMediaProtocol(dir); log("注册声音视频播放协议 " + AppConst.MediaProtocol); }
            catch (Exception ex2) { log("播放协议注册失败（不影响族谱功能）：" + ex2.Message); }
            progress(96);

            if (runAfter)
            {
                try
                {
                    Process.Start(new ProcessStartInfo(Path.Combine(dir, AppConst.AppExe)) { WorkingDirectory = dir, UseShellExecute = true });
                    log("已启动 " + AppConst.AppExe);
                }
                catch (Exception ex) { log("启动失败：" + ex.Message); }
            }
            progress(100);
        }

        public void SilentInstall(string dir)
        {
            installDir = SafeDir(dir);
            desktopShortcut = true; startMenuShortcut = true;
            DoInstall(QuietLog, null);
        }

        static void QuietLog(string s)
        {
            try
            {
                File.AppendAllText(QuietLogPath, DateTime.Now.ToString("HH:mm:ss.fff") + "  " + s + "\r\n", Encoding.UTF8);
            }
            catch { }
        }

        public static string QuietLogPath
        {
            get { return Path.Combine(Path.GetTempPath(), "lyzp_setup.log"); }
        }

        public void SetRunAfter(bool v) { runAfter = v; }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            TopMost = true;
            Activate();
            BringToFront();
        }

        /* 自检：把分步向导的关键状态写成文本，并把每页界面自绘导出为 PNG（不写注册表、不装文件） */
        public static void SelfTest(string path, string shotDir)
        {
            var sb = new StringBuilder();
            var f = new SetupForm(new string[0]);
            f.Show();
            for (int i = 0; i < 8; i++) { Application.DoEvents(); System.Threading.Thread.Sleep(25); }
            f.PerformLayout();
            Application.DoEvents();
            for (int n = 0; n <= 5; n++)
            {
                f.ShowPage(n);
                Application.DoEvents();
                if (n <= 3) sb.AppendLine(f.State(n));
                if (!string.IsNullOrEmpty(shotDir))
                {
                    Directory.CreateDirectory(shotDir);
                    var bmp = new Bitmap(f.Width, f.Height);
                    f.DrawToBitmap(bmp, new Rectangle(0, 0, bmp.Width, bmp.Height));
                    bmp.Save(Path.Combine(shotDir, "page" + n + ".png"), System.Drawing.Imaging.ImageFormat.Png);
                    bmp.Dispose();
                }
            }
            f.ShowPage(3);
            Application.DoEvents();
            sb.AppendLine("确认页 未勾选：button=\"" + f.btnNext.Text + "\" enabled=" + f.btnNext.Enabled);
            f.cbConfirm.Checked = true;
            Application.DoEvents();
            sb.AppendLine("确认页 已勾选：button=\"" + f.btnNext.Text + "\" enabled=" + f.btnNext.Enabled);
            if (!string.IsNullOrEmpty(shotDir))
            {
                var bmp2 = new Bitmap(f.Width, f.Height);
                f.DrawToBitmap(bmp2, new Rectangle(0, 0, bmp2.Width, bmp2.Height));
                bmp2.Save(Path.Combine(shotDir, "page3_checked.png"), System.Drawing.Imaging.ImageFormat.Png);
                bmp2.Dispose();
            }
            f.cbConfirm.Checked = false;
            Application.DoEvents();
            sb.AppendLine("确认页 取消勾选：enabled=" + f.btnNext.Enabled);
            f.cbDesktop.Checked = false;
            f.cbStartMenu.Checked = false;
            f.ShowPage(1);
            Application.DoEvents();
            f.GoNextForTest();
            f.ShowPage(3);
            Application.DoEvents();
            sb.AppendLine("两个快捷方式都不勾时：" + f.status.Text.Replace("\r\n", " | "));
            sb.AppendLine("窗口尺寸：" + f.Width + "x" + f.Height + "  客户端：" + f.ClientSize.Width + "x" + f.ClientSize.Height);
            f.Close();
            File.WriteAllText(path, sb.ToString(), Encoding.UTF8);
        }

        string State(int n)
        {
            return "页" + n + " 标题=\"" + title.Text + "\" 副标题=\"" + subtitle.Text
                 + "\" 上一步可见=" + btnBack.Visible + " 取消可见=" + btnCancel.Visible
                 + " 主按钮=\"" + btnNext.Text + "\" enabled=" + btnNext.Enabled;
        }

        string CompletionText()
        {
            try
            {
                var lb = pages[5].Controls[0] as Label;
                if (lb == null) return "";
                string t = lb.Text.Replace("\r\n", " ");
                return t.Length > 60 ? t.Substring(0, 60) : t;
            }
            catch { return ""; }
        }

        void GoNextForTest()
        {
            desktopShortcut = cbDesktop.Checked;
            startMenuShortcut = cbStartMenu.Checked;
        }

        /* 自检：走完整向导安装路径（点“下一步”逐页确认 → 勾选 → 开始安装 → 等完成页），返回日志 */
        public static void SelfPlay(string dir, string logPath)
        {
            var sb = new StringBuilder();
            var f = new SetupForm(new string[0]);
            f.Show();
            for (int i = 0; i < 8; i++) { Application.DoEvents(); System.Threading.Thread.Sleep(25); }

            f.ShowPage(2);
            f.dirBox.Text = dir;
            Application.DoEvents();
            f.OnNext();                 /* 从“安装位置”页点下一步，安装目录在此步取定 */
            Application.DoEvents();
            sb.AppendLine("安装位置=" + f.installDir + "  当前页=" + f.page);
            f.ShowPage(3);
            Application.DoEvents();
            sb.AppendLine("确认页勾选前 开始安装 enabled=" + f.btnNext.Enabled);
            f.cbConfirm.Checked = true;
            Application.DoEvents();
            sb.AppendLine("确认页勾选后 开始安装 enabled=" + f.btnNext.Enabled);

            f.OnNext();   /* 等价于点“开始安装” */
            var sw = System.Diagnostics.Stopwatch.StartNew();
            while (f.page != 5 && sw.Elapsed.TotalSeconds < 60)
            {
                Application.DoEvents();
                System.Threading.Thread.Sleep(50);
            }
            sb.AppendLine("到达完成页：" + (f.page == 5) + "  用时 " + Math.Round(sw.Elapsed.TotalSeconds, 2) + "s");
            sb.AppendLine("进度条=" + f.bar.Value + "%  主按钮=\"" + f.btnNext.Text + "\" enabled=" + f.btnNext.Enabled
                          + "  启动勾选=" + f.cbRun.Checked);
            sb.AppendLine("日志：");
            sb.AppendLine(f.logBox.Text);
            sb.AppendLine("完成页文案首行：" + f.CompletionText());
            f.Close();
            File.WriteAllText(logPath, sb.ToString(), Encoding.UTF8);
        }
    }

    static class Program
    {
        [STAThread]
        static void Main(string[] argv)
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            bool silent = false, uninstall = false;
            string dirArg = null;
            string selftestPath = null;
            string shotDir = null;
            string playDir = null;

            /* 安装时会把自身复制成“卸载流云族谱.exe”，靠文件名识别卸载身份 */
            try
            {
                string selfName = Path.GetFileNameWithoutExtension(Application.ExecutablePath) ?? "";
                if (selfName.IndexOf("卸载") >= 0) uninstall = true;
            }
            catch { }

            for (int i = 0; i < argv.Length; i++)
            {
                string a = argv[i] ?? "";
                string low = a.ToLowerInvariant();
                if (low == "/s" || low == "-s" || low == "/silent") silent = true;
                else if (low == "/uninstall" || low == "-uninstall" || low == "/u") uninstall = true;
                else if (low.StartsWith("/ui-selftest=")) { selftestPath = a.Substring(13).Trim('"'); }
                else if (low.StartsWith("/ui-shots=")) { shotDir = a.Substring(10).Trim('"'); }
                else if (low.StartsWith("/ui-play=")) { playDir = a.Substring(9).Trim('"'); }
                else if (low.StartsWith("/d=") || low.StartsWith("/dir="))
                {
                    /* NSIS 语义：/D= 之后的全部内容都算目录，允许路径中有空格 */
                    int skip = low.StartsWith("/d=") ? 3 : 5;
                    var sb = new StringBuilder(a.Substring(skip));
                    for (int j = i + 1; j < argv.Length; j++) sb.Append(' ').Append(argv[j]);
                    dirArg = sb.ToString().Trim().Trim('"');
                    break;
                }
            }

            if (uninstall) { RunUninstall(silent); return; }
            if (!string.IsNullOrEmpty(playDir))
            {
                try { SetupForm.SelfPlay(playDir, Path.Combine(playDir, "play.log")); }
                catch (Exception ex)
                {
                    try { File.WriteAllText(Path.Combine(playDir, "play.err"), ex.ToString(), Encoding.UTF8); } catch { }
                    Environment.ExitCode = 3;
                }
                return;
            }
            if (!string.IsNullOrEmpty(selftestPath))
            {
                try { SetupForm.SelfTest(selftestPath, shotDir); }
                catch (Exception ex)
                {
                    File.WriteAllText(selftestPath + ".err", ex.ToString(), Encoding.UTF8);
                    Environment.ExitCode = 2;
                }
                return;
            }
            if (silent)
            {
                try
                {
                    File.WriteAllText(SetupForm.QuietLogPath, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " 静默安装开始 参数=" + string.Join(" ", argv) + "\r\n", Encoding.UTF8);
                    var f = new SetupForm(argv);
                    f.SilentInstall(dirArg ?? AppConst.DefaultDir);
                    File.AppendAllText(SetupForm.QuietLogPath, "退出码 0（成功）\r\n", Encoding.UTF8);
                }
                catch (Exception ex)
                {
                    try
                    {
                        File.AppendAllText(SetupForm.QuietLogPath, "失败：" + ex.ToString() + "\r\n", Encoding.UTF8);
                    }
                    catch { }
                    Environment.ExitCode = 1;
                }
                return;
            }
            try
            {
                Application.Run(new SetupForm(argv));
            }
            catch (Exception ex)
            {
                try
                {
                    File.AppendAllText(SetupForm.QuietLogPath,
                        DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " 向导异常：" + ex.ToString() + "\r\n", Encoding.UTF8);
                }
                catch { }
                MessageBox.Show("安装向导启动失败：" + ex.Message, AppConst.AppName + " 安装程序", MessageBoxButtons.OK, MessageBoxIcon.Error);
                Environment.ExitCode = 1;
            }
        }

        static void RunUninstall(bool silent)
        {
            string dir = AppDirFromRegistry();
            if (dir == null || !Directory.Exists(dir))
            {
                if (!silent) MessageBox.Show("未找到流云族谱的安装记录，可能已经卸载。", "卸载流云族谱", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            if (!silent)
            {
                var r = MessageBox.Show("确定要卸载 流云族谱 V" + AppConst.Ver + " 吗？\r\n\r\n安装目录：" + dir
                    + "\r\n\r\nbak 内的系统设置与备份、photos\\ 内的照片、sound\\ 与 video\\ 内的声音视频会保留。", "卸载流云族谱",
                    MessageBoxButtons.OKCancel, MessageBoxIcon.Question);
                if (r != DialogResult.OK) return;
            }

            Sys.DeleteShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppConst.AppName + ".lnk"));
            Sys.DeleteShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppConst.AppName + ".lnk"));
            Sys.ClearRegistry();

            Sys.TryDeleteDir(Path.Combine(dir, "runtime"));
            Sys.TryDeleteDir(Path.Combine(dir, "fonts"));
            Sys.TryDeleteDirIfEmpty(Path.Combine(dir, "photos"));
            Sys.TryDeleteDirIfEmpty(Path.Combine(dir, "sound"));
            Sys.TryDeleteDirIfEmpty(Path.Combine(dir, "video"));
            Sys.TryDeleteFile(Path.Combine(dir, AppConst.HtmlName));
            Sys.TryDeleteFile(Path.Combine(dir, AppConst.AppExe));
            Sys.TryDeleteFile(Path.Combine(dir, AppConst.MediaExe));
            Sys.TryDeleteFile(Path.Combine(dir, AppConst.IconName));
            Sys.TryDeleteFile(Path.Combine(dir, Path.Combine("bak", "media-helper.json")));

            string uninst = Path.Combine(dir, AppConst.UninstName);
            Sys.DeleteSelfLater(dir);
            if (!silent) MessageBox.Show("已卸载。bak 内的系统设置与备份已保留。", "卸载流云族谱", MessageBoxButtons.OK, MessageBoxIcon.Information);
            GC.KeepAlive(uninst);
        }

        static string AppDirFromRegistry()
        {
            try
            {
                using (var k = Registry.CurrentUser.OpenSubKey(@"Software\流云族谱"))
                {
                    if (k != null)
                    {
                        var v = k.GetValue("InstallDir") as string;
                        if (!string.IsNullOrEmpty(v)) return v;
                    }
                }
            }
            catch { }
            try
            {
                using (var k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + AppConst.Guid))
                {
                    if (k != null)
                    {
                        var u = k.GetValue("UninstallString") as string;
                        if (!string.IsNullOrEmpty(u)) return Path.GetDirectoryName(u.Trim('"'));
                    }
                }
            }
            catch { }
            return null;
        }
    }
}



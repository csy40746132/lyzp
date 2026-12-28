using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using Microsoft.Win32;

class LyzpLauncher
{
    static string ExeFromAppPaths(string exeName)
    {
        string[] roots = new string[] { "HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE" };
        foreach (string root in roots)
        {
            try
            {
                object v = Registry.GetValue(root + @"\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\" + exeName, "", null);
                if (v != null)
                {
                    string p = v.ToString().Trim().Trim('"');
                    if (File.Exists(p)) return p;
                }
            }
            catch { }
        }
        return "";
    }

    static string EdgePath()
    {
        string p = ExeFromAppPaths("msedge.exe");
        if (p != "") return p;
        string[] candidates = new string[] {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Microsoft", "Edge", "Application", "msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Microsoft", "Edge", "Application", "msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Microsoft", "Edge", "Application", "msedge.exe")
        };
        foreach (string f in candidates) if (File.Exists(f)) return f;
        return "";
    }

    static string ChromePath()
    {
        string p = ExeFromAppPaths("chrome.exe");
        if (p != "") return p;
        string[] candidates = new string[] {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Google", "Chrome", "Application", "chrome.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Google", "Chrome", "Application", "chrome.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Google", "Chrome", "Application", "chrome.exe")
        };
        foreach (string f in candidates) if (File.Exists(f)) return f;
        return "";
    }

    static string DefaultBrowserProgId()
    {
        try
        {
            object v = Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice", "ProgId", null);
            return v == null ? "" : v.ToString();
        }
        catch { return ""; }
    }

    static void CopyDirectory(string src, string dst)
    {
        Directory.CreateDirectory(dst);
        foreach (string entry in Directory.GetFileSystemEntries(src))
        {
            string name = Path.GetFileName(entry);
            string target = Path.Combine(dst, name);
            if (Directory.Exists(entry))
            {
                CopyDirectory(entry, target);
            }
            else
            {
                try { File.Copy(entry, target, true); } catch { }
            }
        }
    }

    static string PrepareDataDir(string baseDir)
    {
        string bakDir = Path.Combine(baseDir, "bak");
        string dataDir = Path.Combine(bakDir, "UserData");
        string backupDir = Path.Combine(bakDir, "备份");
        Directory.CreateDirectory(bakDir);
        Directory.CreateDirectory(backupDir);

        // 旧版启动器把配置放在 %LOCALAPPDATA%\流云族谱\UserData；
        // 首次升级到 bak 目录时自动复制一次，避免看起来“数据丢失”。
        string oldDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "流云族谱", "UserData");
        bool newEmpty = !Directory.Exists(dataDir) || Directory.GetFileSystemEntries(dataDir).Length == 0;
        if (newEmpty && Directory.Exists(oldDir))
        {
            try { CopyDirectory(oldDir, dataDir); } catch { }
        }
        Directory.CreateDirectory(dataDir);
        return dataDir;
    }

    [STAThread]
    static void Main()
    {
        try
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string app = Path.Combine(baseDir, "流云族谱.html");
            if (!File.Exists(app))
            {
                MessageBox.Show("未找到主程序文件：\n" + app, "流云族谱", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }

            string edge = EdgePath();
            string chrome = ChromePath();
            string progId = DefaultBrowserProgId().ToLowerInvariant();
            string browser = "";

            // 跟随系统默认浏览器；默认浏览器是 Edge/Chrome 时以应用窗口方式打开。
            if (progId.Contains("edge") && edge != "") browser = edge;
            else if (progId.Contains("chrome") && chrome != "") browser = chrome;
            else browser = edge != "" ? edge : chrome;

            string dataDir;
            try
            {
                dataDir = PrepareDataDir(baseDir);
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "无法在安装目录创建数据文件夹：\n" + Path.Combine(baseDir, "bak") +
                    "\n\n请确认安装目录有写入权限，或重新安装到 D:\\liuyunsoft\\lyzp。\n\n" + ex.Message,
                    "流云族谱", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }

            if (browser == "")
            {
                // 没有 Edge/Chrome 时交给系统默认浏览器打开，不再要求随包浏览器。
                ProcessStartInfo fallback = new ProcessStartInfo(app);
                fallback.UseShellExecute = true;
                Process.Start(fallback);
                return;
            }

            string uri = new Uri(app).AbsoluteUri;
            string args = "--app=\"" + uri + "\""
                + " --user-data-dir=\"" + dataDir + "\""
                + " --no-first-run --no-default-browser-check --disable-sync"
                + " --disable-background-networking --disable-component-update"
                + " --disable-breakpad --allow-file-access-from-files"
                + " --window-size=1500,940";

            ProcessStartInfo psi = new ProcessStartInfo(browser, args);
            psi.WorkingDirectory = baseDir;
            psi.UseShellExecute = false;
            Process.Start(psi);
        }
        catch (Exception ex)
        {
            MessageBox.Show("启动流云族谱失败：\n" + ex.Message, "流云族谱", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}

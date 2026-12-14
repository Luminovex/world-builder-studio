// Build with windows/build.ps1. No system-wide installation or PATH changes.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("World Builder Studio")]
[assembly: AssemblyVersion("0.3.0.0")]
[assembly: AssemblyCompany("Luminovex")]

static class StudioLauncher {
    const string Runtime = "https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.12.16%2B20261211-x86_64-pc-windows-msvc-install_only_stripped.tar.gz";
    const string Digest = "7e10570ab4d0c7b21560f86ddf8b2214f4192a9ec4428c57b8250adab68755cd";
    const string Title = "World Builder Studio";


    static void Run(string file, string args, string dir, bool wait) {
        var start = new ProcessStartInfo(file, args) {
            WorkingDirectory = dir, UseShellExecute = false, CreateNoWindow = true
        };
        start.EnvironmentVariables["WBS_DESKTOP"] = "1";
        start.EnvironmentVariables["PYTHONUTF8"] = "1";
        foreach (string key in new[]{"PYTHONPATH","PYTHONHOME","TCL_LIBRARY","TK_LIBRARY"})
            start.EnvironmentVariables.Remove(key);
        using (var proc = Process.Start(start)) {
            if (!wait) return;
            proc.WaitForExit();
            if (proc.ExitCode != 0)
                throw new Exception(Path.GetFileName(file) + " exited with code " + proc.ExitCode);
        }
    }

    static void Install(string dir, Action<string> status) {
        Directory.CreateDirectory(dir);
        string archive = Path.Combine(dir,"runtime.tar.gz");
        status("Downloading the private Python runtime from GitHub...");
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        using (var client = new WebClient()) {
            client.Headers.Add("User-Agent", "WorldBuilderStudio/0.3.0");
            client.DownloadFile(Runtime,archive);
        }
        using (var hash = SHA256.Create())
        using (var file = File.OpenRead(archive)) {
            string actual = BitConverter.ToString(hash.ComputeHash(file)).Replace("-","").ToLowerInvariant();
            if (actual != Digest) throw new Exception("Python archive checksum mismatch.");
        }
        status("Extracting the verified runtime...");
        Run(Path.Combine(Environment.SystemDirectory,"tar.exe"), "-xf runtime.tar.gz",dir,true);
        File.Delete(archive);
        using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream("studio.zip"))
        using (var zip = new ZipArchive(input,ZipArchiveMode.Read))
            zip.ExtractToDirectory(dir);
        string python = Path.Combine(dir,"python","python.exe");
        status("Installing and verifying pinned packages from PyPI...");
        Run(python, "-I -m pip --isolated --disable-pip-version-check install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.txt",dir,true);
        status("Checking the desktop and map libraries...");
        Run(python, "-E -s -c \"import tkinter,studio,geo_builder,demo; t=tkinter.Tk(); t.withdraw(); t.destroy()\"",dir,true);
        File.WriteAllText(Path.Combine(dir,"READY"), Digest);
    }

    [STAThread]
    static int Main(string[] args) {
        bool test = args.Length==1 && args[0]=="--self-test";
        string phase = "Starting";
        try {
            if (!Environment.Is64BitOperatingSystem) throw new Exception("Windows x64 required.");
            string root=Path.Combine(Environment.GetEnvironmentVariable("LOCALAPPDATA"),"WorldBuilderStudio");
            string dest=Path.Combine(root,"app-0.3.0");
            Directory.CreateDirectory(root);
            using (var mutex=new Mutex(false,"Local\\Luminovex.WorldBuilderStudio.Setup.010")) {
                try { if (!mutex.WaitOne(0)) throw new Exception("Another setup is running."); }
                catch (AbandonedMutexException) {}
                try {
                    if (!File.Exists(Path.Combine(dest,"READY"))) {
                        var form=new Form { Text=Title, Width=510, Height=125,
                            StartPosition=FormStartPosition.CenterScreen, ControlBox=false };
                        var label=new Label {Left=16, Top=15, Width=465, Height=30};
                        form.Controls.Add(label);
                        form.Controls.Add(new ProgressBar {Left=16, Top=52, Width=455, Style=ProgressBarStyle.Marquee});
                        string temp=Path.Combine(root,"setup-"+Guid.NewGuid().ToString("N"));
                        Exception failure=null;
                        var setup=new Thread(delegate() {
                            try {
                                Install(temp,delegate(string msg) {
                                    phase=msg;
                                    if (!test) form.Invoke((Action)delegate { label.Text=msg; });
                                });
                                // Windows scanners can hold a newly installed runtime briefly.
                                for (int attempt=0; ; attempt++) {
                                    try { Directory.Move(temp,dest); break; }
                                    catch (IOException) { if (attempt>=30 || Directory.Exists(dest)) throw; }
                                    catch (UnauthorizedAccessException) { if (attempt>=30) throw; }
                                    Thread.Sleep(400);
                                }
                            } catch (Exception ex) { failure=ex; }
                            finally {
                                if (!test) form.BeginInvoke((Action)delegate { form.Close(); });
                            }
                        });
                        if (test) setup.Start();
                        else {
                            form.Shown += delegate { setup.Start(); };
                            Application.Run(form);
                        }
                        setup.Join();
                        if (failure!=null) throw failure;
                    }
                } finally { mutex.ReleaseMutex(); }
            }
            phase="Starting Studio";
            if (test) {
                Run(Path.Combine(dest,"python","python.exe"),"-E -s -m unittest -v",dest,true);
            } else {
                Run(Path.Combine(dest,"python","pythonw.exe"),"-E -s studio.py",dest,false);
            }
            return 0;
        } catch (Exception ex) {
            string reason=phase+"\n"+ex.Message+"\nCheck your connection and free space, then run this file again.";
            if (test) Console.Error.WriteLine(reason);
            else MessageBox.Show(reason,Title,MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        }
    }
}

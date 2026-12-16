using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
class Launcher {
    [STAThread]
    static void Main() {
        string dir=AppDomain.CurrentDomain.BaseDirectory;
        try {
            var info=new ProcessStartInfo(Path.Combine(dir,@"runtime\pythonw.exe"),"-B overlay.py");
            info.WorkingDirectory=dir;
            info.UseShellExecute=false;
            Process.Start(info);
        } catch(Exception e) {MessageBox.Show(e.Message,"RhythmUI");}
    }
}

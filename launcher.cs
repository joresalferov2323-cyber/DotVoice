using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
using System.Reflection;
[assembly: AssemblyTitle("DotVoice")]
[assembly: AssemblyDescription("Local voice-triggered calls to your Dot")]
[assembly: AssemblyProduct("DotVoice")]
[assembly: AssemblyVersion("0.1.0.0")]
[assembly: AssemblyFileVersion("0.1.0.0")]
static class Program {
    [STAThread]
    static void Main(string[] args) {
        try {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string python = Path.Combine(root, "runtime", "pythonw.exe");
            string script = Path.Combine(root, "dot_voice_gui.py");
            if (!File.Exists(python) || !File.Exists(script)) {
                MessageBox.Show("The portable folder is incomplete. Extract the full archive or reinstall DotVoice.", "DotVoice", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            ProcessStartInfo p = new ProcessStartInfo(python, "\"" + script + "\"");
            p.WorkingDirectory = root;
            p.UseShellExecute = false;
            p.CreateNoWindow = true;
            Process.Start(p);
        } catch (Exception e) {
            MessageBox.Show(e.Message, "DotVoice", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}

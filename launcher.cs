// RouteDL launcher: запускает окно со встроенным Python (runtime\python), системный Python не нужен.
// Сборка (встроена в build_release.ps1):
//   %WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe /nologo /target:winexe /optimize+
//     /out:RouteDL.exe /win32icon:routedl.ico /r:System.Windows.Forms.dll launcher.cs
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("RouteDL")]
[assembly: AssemblyDescription("RouteDL media downloader")]
[assembly: AssemblyCompany("RouteDL")]
[assembly: AssemblyProduct("RouteDL")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]
[assembly: AssemblyInformationalVersion("1.0")]

static class RouteDLLauncher
{
    [STAThread]
    static int Main()
    {
        string dir = Path.GetDirectoryName(Application.ExecutablePath);
        string py = Path.Combine(dir, "runtime", "python", "pythonw.exe");
        string gui = Path.Combine(dir, "routedl_gui.py");
        if (!File.Exists(py) || !File.Exists(gui))
        {
            MessageBox.Show(
                "Не найдена среда выполнения RouteDL (папка runtime\\python).\n" +
                "Переустановите программу или распакуйте архив заново.\n\n" +
                "RouteDL runtime not found (runtime\\python folder).\n" +
                "Reinstall the program or extract the archive again.",
                "RouteDL", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        try
        {
            var psi = new ProcessStartInfo(py, "-B -X utf8 \"" + gui + "\"")
            {
                WorkingDirectory = dir,
                UseShellExecute = false
            };
            // python-embed с ._pth игнорирует переменные PYTHON*, поэтому передаём ключи явно.
            using (var child = Process.Start(psi))
            {
                if (child == null)
                    throw new InvalidOperationException("Could not start pythonw.exe");
                if (child.WaitForExit(2500) && child.ExitCode != 0)
                {
                    MessageBox.Show("Не удалось открыть окно RouteDL. Проверьте установку.\n" +
                        "Could not open RouteDL. Check the installation.\n\nExit code: " + child.ExitCode,
                        "RouteDL", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    return child.ExitCode;
                }
            }
            return 0;
        }
        catch (Exception e)
        {
            MessageBox.Show("Не удалось запустить RouteDL / Failed to start RouteDL:\n" + e.Message,
                "RouteDL", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}

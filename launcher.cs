// Окно принадлежит RouteDL.exe: Windows использует его иконку и путь при закреплении.
// Сборка (встроена в build_release.ps1):
//   %WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe /nologo /target:winexe /platform:x64 /optimize+
//     /out:RouteDL.exe /win32icon:routedl.ico /r:System.Windows.Forms.dll launcher.cs
using System;
using System.ComponentModel;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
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
    // Поиск DLL ограничен системной папкой и поставляемым runtime.
    const uint System32 = 0x800;
    const uint UserDirectories = 0x400;

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool SetDefaultDllDirectories(uint flags);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
    static extern IntPtr AddDllDirectory(string directory);

    // Стабильный ABI CPython: одна точка входа для версий 3.12 и 3.14.
    [DllImport("python3.dll", CallingConvention = CallingConvention.Cdecl, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.UserDirectories | DllImportSearchPath.System32)]
    static extern int Py_Main(int argc,
        [In, MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] argv);

    [STAThread]
    static int Main()
    {
        string host = Assembly.GetExecutingAssembly().Location;
        string dir = Path.GetDirectoryName(host);
        string runtime = Path.Combine(dir, "runtime", "python");
        string gui = Path.Combine(dir, "routedl_gui.py");
        if (!File.Exists(Path.Combine(runtime, "python3.dll")) ||
            !File.Exists(Path.Combine(runtime, "python.exe")) || !File.Exists(gui))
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
            if (!SetDefaultDllDirectories(System32 | UserDirectories) || AddDllDirectory(runtime) == IntPtr.Zero)
                throw new Win32Exception(Marshal.GetLastWin32Error());
            Directory.SetCurrentDirectory(dir);
            // Не передаём командную строку ярлыка интерпретатору.
            string[] argv = { host, "-I", "-B", "-X", "utf8", gui, null };
            int code = Py_Main(argv.Length - 1, argv);
            if (code != 0)
                MessageBox.Show("Не удалось открыть окно RouteDL. Проверьте установку.\n" +
                    "Could not open RouteDL. Check the installation.\n\nExit code: " + code,
                    "RouteDL", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return code;
        }
        catch (Exception e)
        {
            MessageBox.Show("Не удалось запустить RouteDL / Failed to start RouteDL:\n" + e.Message,
                "RouteDL", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}

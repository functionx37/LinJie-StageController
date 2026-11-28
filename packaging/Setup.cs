using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media.Imaging;

internal sealed class Setup
{
    private const string InstallFolderName = "LinJie-StageController";
    private readonly Window window;
    private readonly TextBox location;
    private readonly CheckBox desktopShortcut;
    private readonly CheckBox launchAfterInstall;
    private readonly Button primary;
    private readonly Button cancel;
    private readonly Button close;
    private readonly StackPanel options;
    private readonly StackPanel progress;
    private readonly TextBlock error;
    private readonly bool uninstall;
    private readonly string backend;
    private readonly string installDirectory;
    private bool busy;
    private int exitCode = 2;

    [STAThread]
    private static int Main(string[] args)
    {
        if (args.Length == 2 && args[0] == "verify")
            return VerifyInstaller(args[1]) ? 0 : 21;
        if (args.Length == 3 && args[0] == "prepare")
            return Upgrade.Prepare(args[1], args[2]);
        if (args.Length == 3 && args[0] == "complete-upgrade")
            return Upgrade.Complete(args[1], args[2]);
        if (args.Length != 4 || (args[0] != "install" && args[0] != "uninstall"))
            return 14;
        try
        {
            var app = new Application();
            var setup = new Setup(args);
            app.Run(setup.window);
            return setup.exitCode;
        }
        catch (Exception)
        {
            return 14;
        }
    }

    private static bool VerifyInstaller(string path)
    {
        byte[] marker = Encoding.ASCII.GetBytes("LINJIE-INSTALL-SHA256-v1");
        try
        {
            using (var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read,
                1024 * 1024, FileOptions.SequentialScan))
            using (var reader = new BinaryReader(file))
            using (var hash = SHA256.Create())
            {
                int hashSize = hash.HashSize / 8;
                long payloadSize = file.Length - marker.Length - hashSize;
                if (payloadSize <= 0)
                    return false;
                var buffer = new byte[1024 * 1024];
                while (payloadSize > 0)
                {
                    int count = file.Read(buffer, 0, (int)Math.Min(buffer.Length, payloadSize));
                    if (count == 0)
                        return false;
                    hash.TransformBlock(buffer, 0, count, buffer, 0);
                    payloadSize -= count;
                }
                hash.TransformFinalBlock(buffer, 0, 0);
                return Convert.ToBase64String(reader.ReadBytes(marker.Length)) == Convert.ToBase64String(marker)
                    && Convert.ToBase64String(reader.ReadBytes(hashSize)) == Convert.ToBase64String(hash.Hash);
            }
        }
        catch (IOException)
        {
            return false;
        }
        catch (UnauthorizedAccessException)
        {
            return false;
        }
    }

    private Setup(string[] args)
    {
        uninstall = args[0] == "uninstall";
        backend = args[1];
        installDirectory = Path.GetFullPath(args[2]);
        var assembly = Assembly.GetExecutingAssembly();
        using (var xaml = assembly.GetManifestResourceStream("SetupWindow.xaml"))
            window = (Window)XamlReader.Load(xaml);

        using (var stream = assembly.GetManifestResourceStream("brand.ico"))
        {
            var decoder = new IconBitmapDecoder(stream, BitmapCreateOptions.PreservePixelFormat,
                BitmapCacheOption.OnLoad);
            window.Icon = decoder.Frames[decoder.Frames.Count - 1];
            Find<Image>("Brand").Source = window.Icon;
        }

        window.Title = uninstall ? "卸载临界舞台中控" : "安装临界舞台中控";
        var heading = Find<TextBlock>("Heading");
        heading.Text = uninstall ? "确定卸载临界舞台中控？" : window.Title;
        Find<TextBlock>("ProgressLabel").Text = uninstall ? "正在卸载…" : "正在安装…";
        Find<Grid>("Header").MouseLeftButtonDown += (sender, args2) => window.DragMove();
        Find<Button>("MinimizeWindow").Click += (sender, args2) => SystemCommands.MinimizeWindow(window);
        close = Find<Button>("CloseWindow");
        close.Click += (sender, args2) => window.Close();
        primary = Find<Button>("PrimaryAction");
        primary.Content = uninstall ? "卸载" : "安装";
        primary.IsDefault = !uninstall;
        if (uninstall)
        {
            primary.Style = (Style)window.FindResource("DestructiveButton");
            ArrangeUninstall(heading);
        }
        primary.Click += Run;
        cancel = Find<Button>("CancelAction");
        cancel.Click += (sender, args2) => window.Close();
        location = Find<TextBox>("Location");
        location.Text = installDirectory;
        desktopShortcut = Find<CheckBox>("DesktopShortcut");
        desktopShortcut.IsChecked = args[3] == "1";
        launchAfterInstall = Find<CheckBox>("LaunchAfterInstall");
        Find<Button>("Browse").Click += Browse;
        options = Find<StackPanel>("Options");
        options.Visibility = uninstall ? Visibility.Collapsed : Visibility.Visible;
        progress = Find<StackPanel>("Progress");
        error = Find<TextBlock>("ErrorMessage");
        window.Closing += (sender, args2) => args2.Cancel = busy;
    }

    private void ArrangeUninstall(TextBlock heading)
    {
        window.Width = 320;
        var identity = Find<StackPanel>("Identity");
        identity.Orientation = Orientation.Vertical;
        identity.Margin = new Thickness(20, 60, 20, 46);
        var brand = Find<Image>("Brand");
        brand.Width = brand.Height = 46;
        heading.FontSize = 18;
        heading.Margin = new Thickness(0, 14, 0, 0);
        heading.TextAlignment = TextAlignment.Center;
        heading.TextWrapping = TextWrapping.Wrap;

        var actionBar = Find<Border>("ActionBar");
        actionBar.BorderThickness = new Thickness(0);
        actionBar.Padding = new Thickness(0, 8, 0, 23);
        Find<StackPanel>("ActionButtons").HorizontalAlignment = HorizontalAlignment.Center;
    }

    private T Find<T>(string name) where T : class
    {
        return (T)window.FindName(name);
    }

    private void Browse(object sender, RoutedEventArgs args)
    {
        try
        {
            string selected = FolderPicker.Pick(new WindowInteropHelper(window).Handle, location.Text);
            if (selected != null)
            {
                if (TrySetInstallLocation(selected))
                    error.Visibility = Visibility.Collapsed;
            }
        }
        catch (COMException)
        {
            ShowError("无法打开文件夹选择器，可以直接输入安装路径。");
        }
    }

    private async void Run(object sender, RoutedEventArgs args)
    {
        if (busy)
            return;
        string directory = installDirectory;
        if (!uninstall)
        {
            if (!TrySetInstallLocation(location.Text))
                return;
            directory = location.Text;
        }

        bool shortcut = desktopShortcut.IsChecked == true;
        bool launch = launchAfterInstall.IsChecked == true;
        error.Visibility = Visibility.Collapsed;
        SetBusy(true);
        int result;
        try
        {
            result = await Task.Run(() => RunBackend(directory, shortcut, launch));
        }
        catch (Exception exception)
        {
            if (!(exception is IOException || exception is UnauthorizedAccessException
                || exception is Win32Exception))
                throw;
            result = 14;
        }
        SetBusy(false);
        if (result == 0 || result == 18 || result == 24)
        {
            if (result == 18)
                MessageBox.Show(window, "安装已完成。启动失败，请从开始菜单打开临界舞台中控。",
                    window.Title, MessageBoxButton.OK, MessageBoxImage.Information);
            if (result == 24)
                MessageBox.Show(window, "安装和数据迁移已完成。旧目录中仍有未能清理的副本。",
                    window.Title, MessageBoxButton.OK, MessageBoxImage.Information);
            exitCode = 0;
            window.Close();
            return;
        }

        ShowResultError(result);
    }

    private void ShowResultError(int result)
    {
        switch (result)
        {
            case 10: ShowError("需要 64 位 Windows 10 或更新版本。"); break;
            case 11: ShowError("请退出临界舞台中控，再重试。"); break;
            case 12: ShowError("无法写入这个位置，请选择其他安装文件夹。"); break;
            case 13: ShowError("找不到对应的安装记录，请从 Windows 设置中的“已安装的应用”重试。"); break;
            case 15: ShowError("无法创建快捷方式，请检查当前账户的桌面和开始菜单权限。"); break;
            case 16: ShowError("无法写入 Windows 安装记录，请检查当前账户的权限。"); break;
            case 17: ShowError("检测到更高版本的临界舞台中控，请使用对应版本或更新的安装包。"); break;
            case 19: ShowError("旧版本卸载未完成，请检查旧版安装目录后重试。"); break;
            case 20: ShowError("另一个安装程序正在运行，请等待它完成后重试。"); break;
            case 21: ShowError("安装包完整性校验失败，请重新获取安装包。"); break;
            case 22: ShowError("新位置的 data 文件夹已有内容。请选择其他目录，或先备份并移走该文件夹。"); break;
            case 23: ShowError("无法迁移旧数据。请检查目标位置的空间和权限，或选择原安装目录升级。"); break;
            default:
                ShowError(uninstall ? "卸载未完成，请关闭占用程序文件的软件后重试。"
                                    : "安装未完成，请检查磁盘空间和安装目录的写入权限。");
                break;
        }
    }

    private int RunBackend(string directory, bool shortcut, bool launch)
    {
        string executable = backend;
        string arguments = "/S /DESKTOP=" + (shortcut ? "1" : "0")
            + " /LAUNCH=" + (launch ? "1" : "0") + " /D=" + directory;
        if (uninstall)
        {
            // NSIS can wait for the real worker when it runs from a temporary copy.
            executable = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "uninstall-worker.exe");
            File.Copy(backend, executable, true);
            arguments = "/S _?=" + directory;
        }
        using (var process = Process.Start(new ProcessStartInfo(executable, arguments)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            WorkingDirectory = AppDomain.CurrentDomain.BaseDirectory
        }))
        {
            process.WaitForExit();
            return process.ExitCode;
        }
    }

    private void SetBusy(bool value)
    {
        busy = value;
        if (!uninstall)
            options.Visibility = value ? Visibility.Collapsed : Visibility.Visible;
        progress.Visibility = value ? Visibility.Visible : Visibility.Collapsed;
        primary.IsEnabled = cancel.IsEnabled = close.IsEnabled = !value;
    }

    private void ShowError(string message)
    {
        error.Text = message;
        error.Visibility = Visibility.Visible;
    }

    private bool TrySetInstallLocation(string input)
    {
        try
        {
            location.Text = ResolveInstallDirectory(input, installDirectory);
            return true;
        }
        catch (Exception exception)
        {
            if (!(exception is ArgumentException || exception is NotSupportedException
                || exception is PathTooLongException))
                throw;
            ShowError("安装路径无效，请选择或输入完整的安装路径。");
            return false;
        }
    }

    internal static string ResolveInstallDirectory(string path, string defaultDirectory)
    {
        string input = NormalizeInput(path);
        string fullPath = Path.GetFullPath(input);
        string root = Path.GetPathRoot(fullPath);
        if (!input.StartsWith(root, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("An absolute installation path is required.", "path");

        string directory = fullPath.TrimEnd('\\');
        if (directory.Length == root.TrimEnd('\\').Length)
            return Path.Combine(fullPath, InstallFolderName);

        string folder = Path.GetFileName(directory);
        if (String.Equals(directory, defaultDirectory.TrimEnd('\\'), StringComparison.OrdinalIgnoreCase)
            || String.Equals(folder, InstallFolderName, StringComparison.OrdinalIgnoreCase)
            || String.Equals(folder, "LinJie Stage Controller", StringComparison.OrdinalIgnoreCase)
            || String.Equals(folder, "临界舞台中控", StringComparison.OrdinalIgnoreCase))
            return directory;

        return Path.GetFullPath(Path.Combine(directory, InstallFolderName));
    }

    internal static string NormalizeInput(string input)
    {
        return Environment.ExpandEnvironmentVariables(input.Trim()).Replace('/', '\\');
    }
}

internal static class FolderPicker
{
    private const uint FileSystemFolders = 0x20 | 0x40 | 0x800;
    private const uint FileSystemPath = 0x80058000;
    private const int Cancelled = unchecked((int)0x800704C7);
    private static readonly Guid DialogClass = new Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7");

    internal static string Pick(IntPtr owner, string currentPath)
    {
        var dialog = (IFileDialog)Activator.CreateInstance(Type.GetTypeFromCLSID(DialogClass));
        IShellItem initial = null;
        IShellItem selection = null;
        try
        {
            dialog.SetOptions(FileSystemFolders);
            dialog.SetTitle("选择安装位置");
            currentPath = Setup.NormalizeInput(currentPath);
            var initialPath = currentPath;
            while (!String.IsNullOrEmpty(initialPath) && !Directory.Exists(initialPath))
            {
                try { initialPath = Path.GetDirectoryName(initialPath); }
                catch (ArgumentException) { initialPath = null; }
                catch (PathTooLongException) { initialPath = null; }
            }
            if (!String.IsNullOrEmpty(initialPath))
            {
                Guid itemId = typeof(IShellItem).GUID;
                if (SHCreateItemFromParsingName(initialPath, IntPtr.Zero, ref itemId, out initial) >= 0)
                    dialog.SetFolder(initial);
            }

            int result = dialog.Show(owner);
            if (result == Cancelled)
                return null;
            Marshal.ThrowExceptionForHR(result);
            dialog.GetResult(out selection);
            return selection.GetDisplayName(FileSystemPath);
        }
        finally
        {
            if (initial != null)
                Marshal.ReleaseComObject(initial);
            if (selection != null)
                Marshal.ReleaseComObject(selection);
            Marshal.ReleaseComObject(dialog);
        }
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern int SHCreateItemFromParsingName(
        string path, IntPtr bindContext, ref Guid interfaceId, out IShellItem item);

    [ComImport, Guid("42f85136-db7e-439c-85f1-e4075d135fc8"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IFileDialog
    {
        [PreserveSig] int Show(IntPtr owner);
        void SetFileTypes(uint count, IntPtr filters);
        void SetFileTypeIndex(uint index);
        void GetFileTypeIndex(out uint index);
        void Advise(IntPtr events, out uint cookie);
        void Unadvise(uint cookie);
        void SetOptions(uint options);
        void GetOptions(out uint options);
        void SetDefaultFolder(IShellItem folder);
        void SetFolder(IShellItem folder);
        void GetFolder(out IShellItem folder);
        void GetCurrentSelection(out IShellItem item);
        void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string name);
        void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string name);
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
        void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
        void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
        void GetResult(out IShellItem item);
    }

    [ComImport, Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IShellItem
    {
        void BindToHandler(IntPtr context, ref Guid handler, ref Guid interfaceId, out IntPtr result);
        void GetParent(out IShellItem parent);
        [return: MarshalAs(UnmanagedType.LPWStr)] string GetDisplayName(uint format);
    }
}

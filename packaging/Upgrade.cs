using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32;

internal sealed class Upgrade : IDisposable
{
    private const string AppFile = "LinJie-StageController.exe";
    private const string Product = "LinJie Stage Controller";
    private const string RegistryKeyPath =
        @"Software\Microsoft\Windows\CurrentVersion\Uninstall\LinJie.StageController";
    private const int StaleRegistration = 25;
    private readonly List<Process> older = new List<Process>();
    private readonly Version current;
    private string oldDirectory;
    private string oldUninstaller;
    private InstallData data;
    private bool changingDirectory;
    private bool staleRegistration;

    private Upgrade(Version version)
    {
        current = version;
    }

    internal static int Prepare(string versionText, string directory)
    {
        try
        {
            Version version = ParseVersion(versionText);
            if (version == null)
                return 14;
            using (var upgrade = new Upgrade(version))
            {
                int status = upgrade.Inspect(directory);
                if (status != 0)
                    return status;
                if (!upgrade.CloseOlderProcesses())
                    return 11;
                if (upgrade.staleRegistration)
                    return StaleRegistration;
                return upgrade.changingDirectory || upgrade.RemoveOldInstallation() ? 0 : 19;
            }
        }
        catch (Exception exception)
        {
            if (!IsSetupError(exception))
                throw;
            return 19;
        }
    }

    internal static int Complete(string versionText, string directory)
    {
        try
        {
            Version version = ParseVersion(versionText);
            if (version == null)
                return 14;
            using (var upgrade = new Upgrade(version))
            {
                int status = upgrade.Inspect(directory);
                if (status != 0 || !upgrade.changingDirectory)
                    return status;
                if (!upgrade.CloseOlderProcesses())
                    return 11;
                if (upgrade.data.Exists)
                    return upgrade.data.Transfer(upgrade.RemoveOldInstallation);
                return upgrade.RemoveOldInstallation() ? 0 : 19;
            }
        }
        catch (Exception exception)
        {
            if (!IsSetupError(exception))
                throw;
            return 23;
        }
    }

    private int Inspect(string directory)
    {
        Version target = ReadVersion(Path.Combine(directory, AppFile), Product);
        if (target != null && target > current)
            return 17;

        using (var hive = RegistryKey.OpenBaseKey(RegistryHive.CurrentUser, RegistryView.Registry64))
        using (var key = hive.OpenSubKey(RegistryKeyPath))
        {
            if (key != null)
            {
                int status = InspectRegistration(key.GetValue("InstallLocation") as string,
                    key.GetValue("DisplayVersion") as string, directory);
                if (status != 0)
                    return status;
            }
        }

        int session;
        using (var process = Process.GetCurrentProcess())
            session = process.SessionId;
        var candidates = Process.GetProcessesByName(Path.GetFileNameWithoutExtension(AppFile));
        try
        {
            foreach (var process in candidates)
            {
                try
                {
                    if (process.SessionId != session || process.HasExited)
                        continue;
                    var version = ReadVersion(ProcessPath(process.Id), Product);
                    if (version == null)
                        return 11;
                    if (version > current)
                        return 17;
                    if (version == current)
                        return 11;
                    older.Add(process);
                }
                catch (InvalidOperationException)
                {
                    if (!process.HasExited)
                        return 11;
                }
                catch (Win32Exception)
                {
                    if (!process.HasExited)
                        return 11;
                }
            }
        }
        finally
        {
            foreach (var process in candidates)
                if (!older.Contains(process))
                    process.Dispose();
        }
        return 0;
    }

    private int InspectRegistration(string location, string displayVersion, string directory)
    {
        if (String.IsNullOrEmpty(location) || !Path.IsPathRooted(location))
            return 19;
        location = Path.GetFullPath(location).TrimEnd('\\');
        if (location == Path.GetPathRoot(location + "\\").TrimEnd('\\'))
            return 19;

        string program = Path.Combine(location, AppFile);
        string uninstaller = Path.Combine(location, "uninstall.exe");
        // The installer's write check may already have recreated an empty destination.
        if (IsMissing(program) && IsMissing(uninstaller) && IsMissing(Path.Combine(location, "data")))
        {
            staleRegistration = true;
            return 0;
        }

        var installed = ReadVersion(program, Product);
        var registered = ParseVersion(displayVersion);
        if ((installed != null && installed > current) || (registered != null && registered > current))
            return 17;
        Version installedVersion = installed ?? registered;
        string destination = Path.GetFullPath(directory).TrimEnd('\\');
        bool moving = !String.Equals(destination, location, StringComparison.OrdinalIgnoreCase);
        if (installedVersion == null || (installedVersion == current && !moving))
            return 0;
        if (ReadVersion(uninstaller, "临界舞台中控") != installedVersion)
            return 19;
        oldDirectory = location;
        oldUninstaller = uninstaller;
        changingDirectory = moving;
        if (!changingDirectory)
            return 0;
        if (IsSubdirectory(destination, location) || IsSubdirectory(location, destination))
            return 23;
        data = new InstallData(location, destination);
        try
        {
            return data.CheckDestination();
        }
        catch (IOException)
        {
            return 23;
        }
        catch (UnauthorizedAccessException)
        {
            return 23;
        }
    }

    private static bool IsMissing(string path)
    {
        try
        {
            File.GetAttributes(path);
            return false;
        }
        catch (FileNotFoundException)
        {
            return true;
        }
        catch (DirectoryNotFoundException)
        {
            return true;
        }
    }

    private static bool IsSubdirectory(string child, string parent)
    {
        return child.StartsWith(parent + "\\", StringComparison.OrdinalIgnoreCase);
    }

    private bool CloseOlderProcesses()
    {
        try
        {
            var windows = new List<Process>();
            foreach (var process in older)
            {
                if (!process.HasExited && process.MainWindowHandle != IntPtr.Zero)
                {
                    process.CloseMainWindow();
                    windows.Add(process);
                }
            }
            var wait = Stopwatch.StartNew();
            foreach (var process in windows)
                process.WaitForExit(Math.Max(0, 12000 - (int)wait.ElapsedMilliseconds));
            foreach (var process in older)
            {
                if (process.WaitForExit(1500))
                    continue;
                process.Kill();
                if (!process.WaitForExit(5000))
                    return false;
            }
            return true;
        }
        catch (Exception exception)
        {
            if (!IsSetupError(exception))
                throw;
            return false;
        }
    }

    private bool RemoveOldInstallation()
    {
        if (oldDirectory == null)
            return true;
        // /S _?= runs the uninstaller synchronously from this private temporary copy.
        string worker = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "old-uninstall-worker.exe");
        File.Copy(oldUninstaller, worker, true);
        using (var process = Process.Start(new ProcessStartInfo(worker, "/S _?=" + oldDirectory)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            WorkingDirectory = AppDomain.CurrentDomain.BaseDirectory
        }))
        {
            process.WaitForExit();
            return process.ExitCode == 0
                && !File.Exists(oldUninstaller)
                && !File.Exists(Path.Combine(oldDirectory, AppFile));
        }
    }

    private static Version ReadVersion(string path, string product)
    {
        if (!File.Exists(path))
            return null;
        var info = FileVersionInfo.GetVersionInfo(path);
        return info.ProductName == product ? ParseVersion(info.ProductVersion) : null;
    }

    private static string ProcessPath(int id)
    {
        const uint QueryLimitedInformation = 0x1000;
        IntPtr handle = OpenProcess(QueryLimitedInformation, false, id);
        if (handle == IntPtr.Zero)
            throw new Win32Exception();
        try
        {
            var path = new StringBuilder(32768);
            int size = path.Capacity;
            if (!QueryFullProcessImageName(handle, 0, path, ref size))
                throw new Win32Exception();
            return path.ToString();
        }
        finally
        {
            CloseHandle(handle);
        }
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr OpenProcess(uint access, bool inherit, int id);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool QueryFullProcessImageName(
        IntPtr process, int flags, StringBuilder path, ref int size);

    [DllImport("kernel32.dll")]
    private static extern bool CloseHandle(IntPtr handle);

    private static Version ParseVersion(string text)
    {
        Version parsed;
        return Version.TryParse(text, out parsed)
            ? new Version(parsed.Major, parsed.Minor, Math.Max(0, parsed.Build),
                Math.Max(0, parsed.Revision))
            : null;
    }

    private static bool IsSetupError(Exception exception)
    {
        return exception is IOException || exception is UnauthorizedAccessException
            || exception is Win32Exception || exception is ArgumentException
            || exception is InvalidOperationException || exception is System.Security.SecurityException;
    }

    public void Dispose()
    {
        foreach (var process in older)
            process.Dispose();
    }
}

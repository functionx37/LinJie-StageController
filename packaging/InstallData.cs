using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;

internal sealed class InstallData
{
    private readonly string source;
    private readonly string target;

    internal InstallData(string oldDirectory, string newDirectory)
    {
        source = Path.Combine(oldDirectory, "data");
        target = Path.Combine(newDirectory, "data");
    }

    internal bool Exists
    {
        get { return Directory.Exists(source); }
    }

    internal int CheckDestination()
    {
        if (!Exists)
            return 0;
        CheckDirectoryPath(source);
        CheckDirectoryPath(Path.GetDirectoryName(target));
        return AvailableTarget() ? 0 : 22;
    }

    internal int Transfer(Func<bool> uninstall)
    {
        int status = CheckDestination();
        if (status != 0)
            return status;
        string staging = target + ".migrating-" + Guid.NewGuid().ToString("N");
        bool published = false;
        try
        {
            CopyDirectory(source, staging);
            if (!HaveMatchingCopies(staging))
                return 23;
            if (!AvailableTarget())
                return 22;
            if (Directory.Exists(target))
                Directory.Delete(target);
            Directory.Move(staging, target);
            published = true;

            if (!uninstall())
            {
                // Only discard the new copy if the verified original is still present.
                if (HaveMatchingCopies(target))
                    TryDeleteDirectory(target);
                return 19;
            }

            // Keep any changes made outside the application after the copy was verified.
            if (!HaveMatchingCopies(target))
                return 24;
            return TryDeleteDirectory(source) ? 0 : 24;
        }
        finally
        {
            if (!published)
                TryDeleteDirectory(staging);
        }
    }

    private bool HaveMatchingCopies(string copy)
    {
        try
        {
            return SameFiles(source, copy);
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

    private bool AvailableTarget()
    {
        if (File.Exists(target))
            return false;
        if (!Directory.Exists(target))
            return true;
        RequireDirectPath(target);
        using (var entries = Directory.EnumerateFileSystemEntries(target).GetEnumerator())
            return !entries.MoveNext();
    }

    private static void CheckDirectoryPath(string path)
    {
        for (var dir = new DirectoryInfo(path); dir != null; dir = dir.Parent)
            if (dir.Exists)
                RequireDirectPath(dir.FullName);
    }

    private static void RequireDirectPath(string path)
    {
        if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Cannot migrate a linked directory or file.");
    }

    private static void CopyDirectory(string from, string to)
    {
        RequireDirectPath(from);
        Directory.CreateDirectory(to);
        foreach (string file in Directory.EnumerateFiles(from))
        {
            RequireDirectPath(file);
            File.Copy(file, Path.Combine(to, Path.GetFileName(file)));
        }
        foreach (string directory in Directory.EnumerateDirectories(from))
            CopyDirectory(directory, Path.Combine(to, Path.GetFileName(directory)));
    }

    private static bool SameFiles(string first, string second)
    {
        if (!Directory.Exists(first) || !Directory.Exists(second))
            return false;
        RequireDirectPath(first);
        RequireDirectPath(second);
        string[] left = Directory.GetFileSystemEntries(first);
        if (left.Length != Directory.GetFileSystemEntries(second).Length)
            return false;
        foreach (string path in left)
        {
            RequireDirectPath(path);
            string paired = Path.Combine(second, Path.GetFileName(path));
            if (Directory.Exists(path))
            {
                if (!SameFiles(path, paired))
                    return false;
            }
            else
            {
                if (!File.Exists(paired))
                    return false;
                RequireDirectPath(paired);
                var original = new FileInfo(path);
                var copy = new FileInfo(paired);
                if (original.Length != copy.Length || !SameContent(path, paired))
                    return false;
            }
        }
        return true;
    }

    private static bool SameContent(string first, string second)
    {
        using (var hash = SHA256.Create())
        using (var original = File.OpenRead(first))
        using (var copy = File.OpenRead(second))
            return hash.ComputeHash(original).SequenceEqual(hash.ComputeHash(copy));
    }

    private static bool TryDeleteDirectory(string path)
    {
        try
        {
            if (!Directory.Exists(path))
                return true;
            RequireDirectPath(path);
            foreach (string file in Directory.EnumerateFiles(path))
            {
                RequireDirectPath(file);
                var info = new FileInfo(file);
                if (info.IsReadOnly)
                    info.IsReadOnly = false;
                info.Delete();
            }
            foreach (string directory in Directory.EnumerateDirectories(path))
                if (!TryDeleteDirectory(directory))
                    return false;
            Directory.Delete(path);
            return true;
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
}

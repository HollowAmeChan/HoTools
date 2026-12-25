using System;
using System.Windows;
using HoBody.Studio.Core;

namespace HoBody.Studio;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        for (int i = 0; i < e.Args.Length; i++)
        {
            if (string.Equals(e.Args[i], "--self-test", StringComparison.OrdinalIgnoreCase))
            {
                string? logPath = i + 1 < e.Args.Length ? e.Args[i + 1] : null;
                int exitCode = SelfTest.Run(logPath);
                Shutdown(exitCode);
                return;
            }
        }

        base.OnStartup(e);
        var window = new MainWindow();
        MainWindow = window;
        window.Show();
    }
}

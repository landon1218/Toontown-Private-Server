$source = @'
using System;
using System.Runtime.InteropServices;

public static class ParentProcess {
    [StructLayout(LayoutKind.Sequential)]
    public struct PROCESS_BASIC_INFORMATION {
        public IntPtr Reserved1;
        public IntPtr PebBaseAddress;
        public IntPtr Reserved2_0;
        public IntPtr Reserved2_1;
        public IntPtr UniqueProcessId;
        public IntPtr InheritedFromUniqueProcessId;
    }

    [DllImport("ntdll.dll")]
    public static extern int NtQueryInformationProcess(
        IntPtr processHandle,
        int processInformationClass,
        ref PROCESS_BASIC_INFORMATION processInformation,
        int processInformationLength,
        out int returnLength
    );
}
'@

Add-Type -TypeDefinition $source

function Get-ParentProcessId {
    param([int]$ProcessId)

    $process = Get-Process -Id $ProcessId -ErrorAction Stop
    $info = New-Object ParentProcess+PROCESS_BASIC_INFORMATION
    $returnLength = 0
    [ParentProcess]::NtQueryInformationProcess(
        $process.Handle,
        0,
        [ref]$info,
        [Runtime.InteropServices.Marshal]::SizeOf($info),
        [ref]$returnLength
    ) | Out-Null

    return $info.InheritedFromUniqueProcessId.ToInt32()
}

function Get-ProcessNameById {
    param([int]$ProcessId)

    try {
        return (Get-Process -Id $ProcessId -ErrorAction Stop).ProcessName
    } catch {
        return ''
    }
}

$parentPid = Get-ParentProcessId -ProcessId $PID
$parentName = Get-ProcessNameById -ProcessId $parentPid

# AI_Manager.bat captures this script's output with FOR /F. Windows runs that
# captured command through a temporary "cmd.exe /c ..." process, so our direct
# parent can be that short-lived shell instead of the real manager window.
if ($parentName -ieq 'cmd') {
    try {
        $grandParentPid = Get-ParentProcessId -ProcessId $parentPid
        $grandParentName = Get-ProcessNameById -ProcessId $grandParentPid
        if ($grandParentName -ieq 'cmd') {
            $grandParentPid
            exit 0
        }
    } catch {}
}

$parentPid

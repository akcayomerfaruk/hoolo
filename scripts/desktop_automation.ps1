param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("clock_create", "clock_delete", "clock_toggle", "clock_list", "clock_close", "browser_tabs", "browser_focus_tab")]
    [string]$Action,
    [ValidateSet("clock", "edge", "chrome")]
    [string]$App = "clock",
    [ValidateRange(0, 23)]
    [int]$Hour = 7,
    [ValidateRange(0, 59)]
    [int]$Minute = 0,
    [ValidateLength(1, 80)]
    [string]$Label = "Hoolo alarmı",
    [ValidateLength(0, 160)]
    [string]$TabQuery = "",
    [ValidateLength(0, 120)]
    [string]$RepeatDays = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

trap {
    [pscustomobject]@{ ok = $false; code = "automation_failed"; message = "Windows Saat otomasyonu tamamlanamadı."; diagnostic_line = $_.InvocationInfo.ScriptLineNumber } | ConvertTo-Json -Compress
    exit 0
}

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

if (-not ("HooloDesktopNative" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public sealed class HooloWindowInfo {
    public long Handle { get; set; }
    public int ProcessId { get; set; }
    public string Title { get; set; }
}

public static class HooloDesktopNative {
    public delegate bool EnumWindowsProc(IntPtr window, IntPtr parameter);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool EnumWindows(EnumWindowsProc callback, IntPtr parameter);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool IsWindowVisible(IntPtr window);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr window, StringBuilder text, int maxCount);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool SetForegroundWindow(IntPtr window);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool ShowWindowAsync(IntPtr window, int command);

    [DllImport("user32.dll", CharSet = CharSet.Auto)]
    public static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern IntPtr OpenInputDesktop(uint flags, bool inherit, uint desiredAccess);

    [DllImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CloseDesktop(IntPtr desktop);

    [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetUserObjectInformation(
        IntPtr handle,
        int index,
        StringBuilder information,
        int length,
        out int needed
    );

    public static string GetInputDesktopName() {
        const uint DESKTOP_READOBJECTS = 0x0001;
        const int UOI_NAME = 2;
        var desktop = OpenInputDesktop(0, false, DESKTOP_READOBJECTS);
        if (desktop == IntPtr.Zero) return "";
        try {
            var name = new StringBuilder(256);
            int needed;
            return GetUserObjectInformation(desktop, UOI_NAME, name, name.Capacity * 2, out needed)
                ? name.ToString()
                : "";
        } finally {
            CloseDesktop(desktop);
        }
    }

    public static List<HooloWindowInfo> ListVisibleWindows() {
        var results = new List<HooloWindowInfo>();
        EnumWindows(delegate (IntPtr window, IntPtr parameter) {
            if (!IsWindowVisible(window)) return true;
            var title = new StringBuilder(512);
            GetWindowText(window, title, title.Capacity);
            if (title.Length == 0) return true;
            uint processId;
            GetWindowThreadProcessId(window, out processId);
            results.Add(new HooloWindowInfo { Handle = window.ToInt64(), ProcessId = (int)processId, Title = title.ToString() });
            return true;
        }, IntPtr.Zero);
        return results;
    }

    public static void CloseWindow(IntPtr window) {
        const uint WM_SYSCOMMAND = 0x0112;
        const uint SC_CLOSE = 0xF060;
        SendMessage(window, WM_SYSCOMMAND, new IntPtr((long)SC_CLOSE), IntPtr.Zero);
    }
}
"@
}

$catalog = @{
    clock      = @{ Processes = @("Clock", "Time", "ApplicationFrameHost"); Titles = @("Saat", "Clock", "Alarms & Clock") }
    edge       = @{ Processes = @("msedge"); Titles = @("Edge") }
    chrome     = @{ Processes = @("chrome"); Titles = @("Google Chrome") }
}

function Get-HooloWindows {
    $items = @()
    foreach ($window in [HooloDesktopNative]::ListVisibleWindows()) {
        try { $process = Get-Process -Id $window.ProcessId -ErrorAction Stop } catch { continue }
        $items += [pscustomobject]@{
            handle = $window.Handle
            process_id = $window.ProcessId
            process_name = $process.ProcessName
            title = $window.Title.Substring(0, [Math]::Min($window.Title.Length, 300))
        }
    }
    return $items
}

function Find-HooloWindows([string]$AppId) {
    $definition = $catalog[$AppId]
    $matches = @()
    foreach ($window in Get-HooloWindows) {
        $processMatch = $definition.Processes -contains $window.process_name
        $titleMatch = $false
        foreach ($fragment in $definition.Titles) {
            if ($window.title.IndexOf($fragment, [StringComparison]::OrdinalIgnoreCase) -ge 0) { $titleMatch = $true; break }
        }
        if ($processMatch -and $titleMatch) { $matches += $window }
    }
    return $matches
}

function Find-HooloWindow([string]$AppId) {
    $matches = @(Find-HooloWindows $AppId)
    if ($matches.Count -gt 0) { return $matches[0] }
    return $null
}

function Get-HooloProcessCondition([string]$AppId) {
    $processConditions = @()
    foreach ($processName in $catalog[$AppId].Processes) {
        foreach ($process in @(Get-Process -Name $processName -ErrorAction SilentlyContinue)) {
            $processConditions += [System.Windows.Automation.PropertyCondition]::new(
                [System.Windows.Automation.AutomationElement]::ProcessIdProperty,
                [int]$process.Id
            )
        }
    }
    if ($processConditions.Count -eq 0) { return $null }
    if ($processConditions.Count -eq 1) { return $processConditions[0] }
    return [System.Windows.Automation.OrCondition]::new($processConditions)
}

function Find-HooloElements([string]$AppId, $SelectorCondition) {
    $processCondition = Get-HooloProcessCondition $AppId
    if ($null -eq $processCondition) { return ,@() }
    $scoped = [System.Windows.Automation.AndCondition]::new(@($processCondition, $SelectorCondition))
    $found = [System.Windows.Automation.AutomationElement]::RootElement.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        $scoped
    )
    # AutomationElementCollection is not reliably enumerated by PowerShell.
    # Return actual AutomationElement values so callers do not treat a whole
    # collection of Clock cards as one synthetic card.
    $elements = @()
    for ($index = 0; $index -lt $found.Count; $index++) {
        $elements += $found.Item($index)
    }
    return $elements
}

function Find-HooloUniqueById([string]$AppId, [string]$Id) {
    $condition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::AutomationIdProperty,
        $Id
    )
    $matches = @(Find-HooloElements $AppId $condition)
    if ($matches.Count -ne 1) { return $null }
    return $matches[0]
}

function Find-HooloAlarmItemsByLabel([string]$AlarmLabel) {
    $itemCondition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::AutomationIdProperty,
        "AlarmViewGrid"
    )
    $nameCondition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::AutomationIdProperty,
        "AlarmName"
    )
    $matches = @()
    $alarmItems = Find-HooloElements "clock" $itemCondition
    for ($index = 0; $index -lt $alarmItems.Count; $index++) {
        $alarmItem = $alarmItems[$index]
        try {
            $accessibleName = [string]$alarmItem.Current.Name
            $names = $alarmItem.FindAll(
                [System.Windows.Automation.TreeScope]::Descendants,
                $nameCondition
            )
            $childName = if ($names.Count -eq 1) { [string]$names.Item(0).Current.Name } else { "" }
            $delimitedLabel = "," + $AlarmLabel + ","
            if ($names.Count -eq 1 -and (
                $childName.Equals($AlarmLabel, [StringComparison]::Ordinal) -or
                $accessibleName.IndexOf($delimitedLabel, [StringComparison]::Ordinal) -ge 0
            )) {
                $matches += $alarmItem
            }
        } catch { continue }
    }
    return $matches
}

function Invoke-HooloElement($Element) {
    $invoke = $Element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $invoke.Invoke()
}

function Set-HooloElementValue($Element, [string]$Value) {
    $valuePattern = $Element.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    if ($valuePattern.Current.IsReadOnly) { throw "UI Automation alanı salt okunur." }
    $valuePattern.SetValue($Value)
}

function Toggle-HooloElement($Element, [bool]$Enabled) {
    $toggle = $null
    if (-not $Element.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$toggle)) { throw "Kontrol Toggle desenini desteklemiyor." }
    $isOn = $toggle.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On
    if ($isOn -ne $Enabled) { $toggle.Toggle() }
}

function Get-HooloBrowserTabs([string]$AppId, $WindowRoot, $WindowInfo) {
    $tabCondition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::TabItem
    )
    $elements = $WindowRoot.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        $tabCondition
    )
    $tabs = @()
    for ($index = 0; $index -lt $elements.Count -and $tabs.Count -lt 80; $index++) {
        try {
            $element = $elements[$index]
            $title = ([string]$element.Current.Name).Trim()
            if (-not $title) { continue }
            $selected = $false
            $selectionPattern = $null
            if ($element.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$selectionPattern)) {
                $selected = [bool]$selectionPattern.Current.IsSelected
            }
            $walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
            $parent = $walker.GetParent($element)
            $grandparent = if ($null -ne $parent) { $walker.GetParent($parent) } else { $null }
            $automationId = [string]$element.Current.AutomationId
            $parentType = if ($null -ne $parent) { [string]$parent.Current.ControlType.ProgrammaticName } else { "" }
            $grandparentType = if ($null -ne $grandparent) { [string]$grandparent.Current.ControlType.ProgrammaticName } else { "" }
            $grandparentId = if ($null -ne $grandparent) { [string]$grandparent.Current.AutomationId } else { "" }
            # Chromium's actual browser tabs are direct tab-strip view items. Page-level ARIA tabs
            # expose TabItem too, so they must never be treated as browser chrome.
            $isEdgeTab = $AppId -eq "edge" -and $parentType -eq "ControlType.Pane"
            $isChromeTab = (
                $AppId -eq "chrome" -and
                $parentType -eq "ControlType.Tab" -and
                $grandparentType -eq "ControlType.Pane" -and
                $grandparentId -match '^view_[0-9]+$'
            )
            if ($automationId -notmatch '^view_[0-9]+$' -or (-not $isEdgeTab -and -not $isChromeTab)) {
                continue
            }
            $tabs += [pscustomobject]@{
                title = $title.Substring(0, [Math]::Min($title.Length, 200))
                selected = $selected
                window = $WindowInfo
                element = $element
            }
        } catch { continue }
    }
    return $tabs
}

$inputDesktop = [HooloDesktopNative]::GetInputDesktopName()
if (-not $inputDesktop) {
    [pscustomobject]@{
        ok = $false
        code = "desktop_state_unavailable"
        message = "Windows giriş masaüstünün güvenlik durumu doğrulanamadı; otomasyon çalıştırılmadı."
    } | ConvertTo-Json -Compress
    exit 0
}
if (-not $inputDesktop.Equals("Default", [StringComparison]::OrdinalIgnoreCase)) {
    [pscustomobject]@{
        ok = $false
        code = "secure_desktop_blocked"
        message = "Windows UAC güvenli masaüstü açık. Hoolo bu yüzeyi aşmaz; işlemi bilgisayardan onaylayın veya iptal edin."
    } | ConvertTo-Json -Compress
    exit 0
}
$target = Find-HooloWindow $App
if ($null -eq $target) {
    [pscustomobject]@{ ok = $false; code = "window_not_found"; message = "Hedef uygulama penceresi bulunamadı." } | ConvertTo-Json -Compress
    exit 0
}

$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$target.handle)
if ($null -eq $root) {
    [pscustomobject]@{ ok = $false; code = "automation_unavailable"; message = "UI Automation ağacı okunamadı." } | ConvertTo-Json -Compress
    exit 0
}

if ($Action -eq "browser_tabs" -or $Action -eq "browser_focus_tab") {
    if ($App -notin @("edge", "chrome")) {
        [pscustomobject]@{ ok = $false; code = "app_not_allowed"; message = "Sekme denetimi yalnızca doğrulanmış Edge ve Chrome adaptörlerinde kullanılabilir." } | ConvertTo-Json -Compress
        exit 0
    }
    $tabs = @()
    foreach ($browserWindow in @(Find-HooloWindows $App)) {
        try {
            $windowRoot = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$browserWindow.handle)
            if ($null -ne $windowRoot) {
                $tabs += @(Get-HooloBrowserTabs $App $windowRoot $browserWindow)
            }
        } catch { continue }
    }
    if ($tabs.Count -eq 0) {
        [pscustomobject]@{ ok = $false; code = "tabs_unavailable"; message = "Tarayıcı sekmeleri erişilebilirlik ağacında bulunamadı." } | ConvertTo-Json -Compress
        exit 0
    }
    if ($Action -eq "browser_tabs") {
        $publicTabs = @($tabs | ForEach-Object {
            [pscustomobject]@{
                title = $_.title
                selected = $_.selected
                window_title = $_.window.title
            }
        })
        [pscustomobject]@{ ok = $true; browser = $App; tabs = $publicTabs } | ConvertTo-Json -Depth 5 -Compress
        exit 0
    }
    $query = $TabQuery.Trim()
    if (-not $query) {
        [pscustomobject]@{ ok = $false; code = "query_required"; message = "Öne getirilecek sekmenin adı gerekli." } | ConvertTo-Json -Compress
        exit 0
    }
    $exact = @($tabs | Where-Object { $_.title.Equals($query, [StringComparison]::OrdinalIgnoreCase) })
    $candidates = @()
    if ($exact.Count -gt 0) {
        $candidates = @($exact)
    } else {
        $candidates = @($tabs | Where-Object { $_.title.IndexOf($query, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
    }
    if ($candidates.Count -eq 0) {
        [pscustomobject]@{ ok = $false; code = "tab_not_found"; message = "Bu adla eşleşen açık sekme bulunamadı." } | ConvertTo-Json -Compress
        exit 0
    }
    if ($candidates.Count -ne 1) {
        [pscustomobject]@{ ok = $false; code = "ambiguous_tab"; match_count = $candidates.Count; message = "Birden fazla sekme eşleşti; hiçbir sekme değiştirilmedi." } | ConvertTo-Json -Compress
        exit 0
    }
    try {
        $selectionPattern = $null
        if (-not $candidates[0].element.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$selectionPattern)) {
            [pscustomobject]@{ ok = $false; code = "pattern_unavailable"; message = "Sekme seçme erişilebilirlik deseni kullanılamıyor." } | ConvertTo-Json -Compress
            exit 0
        }
        $selectionPattern.Select()
        $null = [HooloDesktopNative]::ShowWindowAsync([IntPtr]$candidates[0].window.handle, 9)
        $focused = [HooloDesktopNative]::SetForegroundWindow([IntPtr]$candidates[0].window.handle)
        [pscustomobject]@{ ok = $true; code = "tab_focused"; browser = $App; title = $candidates[0].title; window_focused = $focused } | ConvertTo-Json -Compress
    } catch {
        [pscustomobject]@{ ok = $false; code = "automation_failed"; message = "Tarayıcı sekmesi güvenli biçimde öne getirilemedi." } | ConvertTo-Json -Compress
    }
    exit 0
}

if ($Action -eq "clock_create" -or $Action -eq "clock_delete" -or $Action -eq "clock_toggle" -or $Action -eq "clock_list") {
    if ($App -ne "clock") {
        [pscustomobject]@{ ok = $false; code = "app_not_allowed"; message = "Bu eylem yalnızca Windows Saat uygulamasında kullanılabilir." } | ConvertTo-Json -Compress
        exit 0
    }
}

if ($Action -eq "clock_toggle") {
    $alarmItems = @(Find-HooloAlarmItemsByLabel $Label)
    if ($alarmItems.Count -ne 1) {
        [pscustomobject]@{ ok = $false; code = "ambiguous_alarm"; message = "Aç/kapatılacak alarm benzersiz bulunamadı." } | ConvertTo-Json -Compress
        exit 0
    }
    $toggle = $null
    if (-not $alarmItems[0].TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$toggle)) {
        [pscustomobject]@{ ok = $false; code = "pattern_unavailable"; message = "Alarm aç/kapat denetimi kullanılamıyor." } | ConvertTo-Json -Compress
        exit 0
    }
    $toggle.Toggle()
    [pscustomobject]@{ ok = $true; code = "toggled"; label = $Label } | ConvertTo-Json -Compress
    exit 0
}

if ($Action -eq "clock_list") {
    $itemCondition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::AutomationIdProperty, "AlarmViewGrid")
    $nameCondition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::AutomationIdProperty, "AlarmName")
    $timeCondition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::AutomationIdProperty, "AlarmTime")
    $toggleCondition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::AutomationIdProperty, "AlarmToggleSwitch")
    $alarms = @()
    $alarmItems = @(Find-HooloElements "clock" $itemCondition)
    # Recent Clock builds sometimes return the whole alarm collection as one
    # DataItem. Its accessible summary repeats the four fields for every card.
    # Parse those repeated groups before attempting the per-card tree path.
    $allToggleNodes = @(Find-HooloElements "clock" $toggleCondition)
    foreach ($item in $alarmItems) {
        try {
            $combinedRaw = (([string]$item.Current.Name).Trim() -replace '[\u200e\u200f\u202a-\u202e]', '')
            $combinedParts = @($combinedRaw.Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            for ($partIndex = 0; $partIndex -le ($combinedParts.Count - 4); $partIndex++) {
                if ($combinedParts[$partIndex] -notlike 'Alarm*' -or $combinedParts[$partIndex + 2] -notmatch '^\d{1,2}\D+\d{2}$') { continue }
                $alarmLabel = $combinedParts[$partIndex + 1]
                $sameLabel = @($alarms | Where-Object { $_.label -eq $alarmLabel })
                if (-not $alarmLabel -or $sameLabel.Count -gt 0) { continue }
                $enabled = $null
                $toggleIndex = $alarms.Count
                if ($toggleIndex -lt $allToggleNodes.Count) {
                    $togglePattern = $null
                    if ($allToggleNodes[$toggleIndex].TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$togglePattern)) {
                        $enabled = $togglePattern.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On
                    }
                }
                $alarms += [pscustomobject]@{
                    label = $alarmLabel.Substring(0, [Math]::Min($alarmLabel.Length, 80))
                    time = ($combinedParts[$partIndex + 2] -replace '[^\d:]', '')
                    enabled = $enabled
                    repeat = $combinedParts[$partIndex + 3]
                    accessibility_summary = $combinedRaw.Substring(0, [Math]::Min($combinedRaw.Length, 240))
                }
            }
        } catch { continue }
    }
    if ($alarms.Count -eq 0) { foreach ($item in $alarmItems) {
        try {
            $raw = ([string]$item.Current.Name).Trim()
            # Some Windows Clock XAML views expose the alarm card but omit its
            # visual children from Descendants. Its accessible Name is stable.
            $normalizedRaw = $raw -replace '[\u200e\u200f\u202a-\u202e]', ''
            $parts = @($normalizedRaw.Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            $names = $item.FindAll([System.Windows.Automation.TreeScope]::Descendants, $nameCondition)
            $alarmLabel = if ($names.Count -eq 1) { ([string]$names.Item(0).Current.Name).Trim() } else { "" }
            $timeNode = $item.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $timeCondition)
            $time = if ($null -ne $timeNode) { ([string]$timeNode.Current.Name).Trim() } else { "" }
            $timeIndex = -1
            for ($index = 0; $index -lt $parts.Count; $index++) {
                if ($parts[$index] -match '^\d{1,2}\D+\d{2}$') {
                    $timeIndex = $index
                    if (-not $time) { $time = ($parts[$index] -replace '[^\d:]', '') }
                    break
                }
            }
            if (-not $alarmLabel -and $timeIndex -gt 0) { $alarmLabel = $parts[$timeIndex - 1] }
            if (-not $alarmLabel -or -not $raw) { continue }
            $enabled = $null
            $toggle = $null
            if ($item.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$toggle)) { $enabled = $toggle.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On }
            if ($null -eq $toggle) {
                $toggleNode = $item.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $toggleCondition)
                if ($null -ne $toggleNode -and $toggleNode.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$toggle)) {
                    $enabled = $toggle.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On
                }
            }
            $repeat = if ($raw -match ',(Her gün|Her hafta içi|Tek seferlik|Pazartesi.*),?$') { $Matches[1] } else { "" }
            if ($timeIndex -ge 0 -and $timeIndex -lt ($parts.Count - 1)) { $repeat = $parts[$timeIndex + 1] }
            $alarms += [pscustomobject]@{ label = $alarmLabel.Substring(0, [Math]::Min($alarmLabel.Length, 80)); time = $time; enabled = $enabled; repeat = $repeat; accessibility_summary = $raw.Substring(0, [Math]::Min($raw.Length, 240)) }
        } catch { continue }
    } }
    if ($alarms.Count -eq 0 -and $null -eq (Find-HooloUniqueById "clock" "AddAlarmButton")) {
        [pscustomobject]@{ ok = $false; code = "not_ready"; message = "Windows Saat alarm listesi henüz hazır değil." } | ConvertTo-Json -Compress
        exit 0
    }
    [pscustomobject]@{ ok = $true; code = "listed"; alarms = @($alarms); detected_cards = $alarmItems.Count } | ConvertTo-Json -Depth 4 -Compress
    exit 0
}

if ($Action -eq "clock_close") {
    $clockWindow = Find-HooloWindow "clock"
    if ($null -eq $clockWindow) {
        [pscustomobject]@{ ok = $true; code = "already_closed" } | ConvertTo-Json -Compress
        exit 0
    }
    [HooloDesktopNative]::CloseWindow([IntPtr]$clockWindow.handle)
    [pscustomobject]@{ ok = $true; code = "closed" } | ConvertTo-Json -Compress
    exit 0
}

if ($Action -eq "clock_delete") {
    $alarmItems = @(Find-HooloAlarmItemsByLabel $Label)
    if ($alarmItems.Count -eq 0) {
        [pscustomobject]@{ ok = $true; code = "not_found"; message = "Bu başlıkta alarm bulunamadı."; label = $Label } | ConvertTo-Json -Compress
        exit 0
    }
    if ($alarmItems.Count -ne 1) {
        [pscustomobject]@{ ok = $false; code = "ambiguous_alarm"; message = "Aynı başlıkta birden fazla alarm bulundu; hiçbir alarm silinmedi."; label = $Label } | ConvertTo-Json -Compress
        exit 0
    }

    $doneButton = Find-HooloUniqueById "clock" "DoneButton"
    if ($null -eq $doneButton) {
        $editButton = Find-HooloUniqueById "clock" "EditAlarmsButton"
        if ($null -eq $editButton) {
            [pscustomobject]@{ ok = $false; code = "ui_changed"; message = "Alarm düzenleme düğmesi benzersiz olarak bulunamadı." } | ConvertTo-Json -Compress
            exit 0
        }
        Invoke-HooloElement $editButton
        Start-Sleep -Milliseconds 350
    }

    $alarmItems = @(Find-HooloAlarmItemsByLabel $Label)
    if ($alarmItems.Count -ne 1) {
        $doneButton = Find-HooloUniqueById "clock" "DoneButton"
        if ($null -ne $doneButton) { Invoke-HooloElement $doneButton }
        [pscustomobject]@{ ok = $false; code = "ui_changed"; message = "Silinecek alarm düzenleme görünümünde benzersiz bulunamadı." } | ConvertTo-Json -Compress
        exit 0
    }
    $deleteCondition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::AutomationIdProperty,
        "DeleteButton"
    )
    $deleteButtons = $alarmItems[0].FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        $deleteCondition
    )
    if ($deleteButtons.Count -ne 1) {
        $doneButton = Find-HooloUniqueById "clock" "DoneButton"
        if ($null -ne $doneButton) { Invoke-HooloElement $doneButton }
        [pscustomobject]@{ ok = $false; code = "ui_changed"; message = "Alarm silme düğmesi benzersiz olarak bulunamadı; hiçbir alarm silinmedi." } | ConvertTo-Json -Compress
        exit 0
    }
    try {
        Invoke-HooloElement $deleteButtons[0]
        Start-Sleep -Milliseconds 450
    } catch {
        $doneButton = Find-HooloUniqueById "clock" "DoneButton"
        if ($null -ne $doneButton) { Invoke-HooloElement $doneButton }
        [pscustomobject]@{ ok = $false; code = "automation_failed"; message = "Alarm güvenli biçimde silinemedi." } | ConvertTo-Json -Compress
        exit 0
    }
    $remaining = @(Find-HooloAlarmItemsByLabel $Label)
    $doneButton = Find-HooloUniqueById "clock" "DoneButton"
    if ($null -ne $doneButton) { Invoke-HooloElement $doneButton }
    if ($remaining.Count -ne 0) {
        [pscustomobject]@{ ok = $false; code = "verification_failed"; message = "Saat uygulaması alarmın silindiğini doğrulamadı." } | ConvertTo-Json -Compress
        exit 0
    }
    [pscustomobject]@{ ok = $true; code = "deleted"; message = "Alarm Saat uygulamasından kaldırıldı."; label = $Label } | ConvertTo-Json -Compress
    exit 0
}

if ($Action -eq "clock_create") {
    $alarmItemsCondition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::AutomationIdProperty,
        "AlarmViewGrid"
    )
    $existingAlarmItems = Find-HooloElements "clock" $alarmItemsCondition
    for ($index = 0; $index -lt $existingAlarmItems.Count; $index++) {
        $alarmItem = $existingAlarmItems[$index]
        try {
            $itemName = [string]$alarmItem.Current.Name
            if ($itemName.IndexOf($Label, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and $itemName -match "\b$Hour\D+$('{0:D2}' -f $Minute)\b") {
                [pscustomobject]@{ ok = $true; code = "already_exists"; message = "Aynı saat ve başlıkta alarm zaten var."; hour = $Hour; minute = $Minute; label = $Label } | ConvertTo-Json -Compress
                exit 0
            }
        } catch { continue }
    }

    $editFlyout = Find-HooloUniqueById "clock" "EditFlyout"
    if ($null -eq $editFlyout) {
        $addButton = Find-HooloUniqueById "clock" "AddAlarmButton"
        if ($null -eq $addButton) {
            [pscustomobject]@{ ok = $false; code = "ui_changed"; message = "Alarm ekleme düğmesi benzersiz olarak bulunamadı." } | ConvertTo-Json -Compress
            exit 0
        }
        Invoke-HooloElement $addButton
        Start-Sleep -Milliseconds 350
    }

    $hourPicker = Find-HooloUniqueById "clock" "HourPicker"
    $minutePicker = Find-HooloUniqueById "clock" "MinutePicker"
    $saveButton = Find-HooloUniqueById "clock" "PrimaryButton"
    $editCondition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Edit
    )
    $editFields = Find-HooloElements "clock" $editCondition
    if ($null -eq $hourPicker -or $null -eq $minutePicker -or $null -eq $saveButton -or $editFields.Count -ne 1) {
        [pscustomobject]@{ ok = $false; code = "ui_changed"; message = "Alarm formunun alanları beklenen biçimde bulunamadı; rastgele işlem yapılmadı." } | ConvertTo-Json -Compress
        exit 0
    }
    try {
        Set-HooloElementValue $hourPicker ([string]$Hour)
        Set-HooloElementValue $minutePicker ([string]$Minute)
        Set-HooloElementValue $editFields[0] $Label
        $days = @($RepeatDays.Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        if ($days.Count -gt 0) {
            $repeatBox = Find-HooloUniqueById "clock" "RepeatCheckBox"
            if ($null -eq $repeatBox) { throw "Tekrar kutusu bulunamadı." }
            Toggle-HooloElement $repeatBox $true
            foreach ($day in $days) {
                $condition = [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty, $day)
                $matches = @(Find-HooloElements "clock" $condition)
                if ($matches.Count -ne 1) { throw "Tekrar günü benzersiz bulunamadı." }
                Toggle-HooloElement $matches[0] $true
            }
        }
        Invoke-HooloElement $saveButton
    } catch {
        [pscustomobject]@{ ok = $false; code = "automation_failed"; message = "Alarm alanları güvenli biçimde doldurulamadı." } | ConvertTo-Json -Compress
        exit 0
    }
    Start-Sleep -Milliseconds 500
    $verifiedItems = @(Find-HooloAlarmItemsByLabel $Label)
    if ($verifiedItems.Count -ne 1) {
        [pscustomobject]@{ ok = $false; code = "verification_failed"; message = "Saat uygulaması alarmı kaydettiğini doğrulamadı." } | ConvertTo-Json -Compress
        exit 0
    }
    [pscustomobject]@{ ok = $true; code = "created"; message = "Alarm Saat uygulamasında oluşturuldu."; hour = $Hour; minute = $Minute; label = $Label } | ConvertTo-Json -Compress
    exit 0
}

$conditions = @()
if ($AutomationId) { $conditions += [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::AutomationIdProperty, $AutomationId) }
if ($Name) { $conditions += [System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty, $Name) }
if ($conditions.Count -eq 0) {
    [pscustomobject]@{ ok = $false; code = "selector_required"; message = "AutomationId veya tam kontrol adı gerekli." } | ConvertTo-Json -Compress
    exit 0
}
$condition = if ($conditions.Count -eq 1) { $conditions[0] } else { [System.Windows.Automation.AndCondition]::new($conditions) }
$processCondition = Get-HooloProcessCondition $App
if ($null -eq $processCondition) {
    [pscustomobject]@{ ok = $false; code = "process_not_found"; message = "Hedef uygulama işlemi bulunamadı." } | ConvertTo-Json -Compress
    exit 0
}
$matches = Find-HooloElements $App $condition
if ($matches.Count -ne 1) {
    [pscustomobject]@{ ok = $false; code = "ambiguous_selector"; match_count = $matches.Count; message = "Kontrol tam ve benzersiz olarak bulunamadı." } | ConvertTo-Json -Compress
    exit 0
}
$element = $matches[0]
try {
    $invoke = $element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $invoke.Invoke()
    [pscustomobject]@{ ok = $true; code = "invoked"; name = $element.Current.Name; automation_id = $element.Current.AutomationId } | ConvertTo-Json -Compress
} catch {
    [pscustomobject]@{ ok = $false; code = "pattern_unavailable"; message = "Kontrol Invoke desenini desteklemiyor." } | ConvertTo-Json -Compress
}

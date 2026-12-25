# The things of a window, for client/hands.py: one JSON request a line in, one answer a line out.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, UIAutomationClientsideProviders, WindowsBase
$post = Add-Type -PassThru -Name Post -Namespace Deskmate -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr window, uint message, IntPtr w, IntPtr l);
[DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr context);
[DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
'@
# places in real pixels, whatever the screens are scaled to (-4: per monitor)
[void]$post::SetProcessDpiAwarenessContext([IntPtr](-4)); [void]$post::SetThreadDpiAwarenessContext([IntPtr](-4))
# without these, the buttons of ordinary programs are nameless panes
$table = [UIAutomationClientsideProviders.UIAutomationClientSideProviders].GetField('ClientSideProviderDescriptionTable').GetValue($null)
try { [System.Windows.Automation.ClientSettings]::RegisterClientSideProviders($table) }
catch { [System.Windows.Automation.ClientSettings]::RegisterClientSideProviders($table) }  # the first call always fails inside powershell.exe, which has no entry assembly
$AE = [System.Windows.Automation.AutomationElement]
$found = @{}
$secret = @{}

function Same($a, $b) { New-Object System.Windows.Automation.PropertyCondition($a, $b) }
function Any-Of($list) { New-Object System.Windows.Automation.OrCondition(, [System.Windows.Automation.Condition[]]$list) }
function All-Of($list) { New-Object System.Windows.Automation.AndCondition(, [System.Windows.Automation.Condition[]]$list) }
$usable = Any-Of @((Same $AE::IsInvokePatternAvailableProperty $true), (Same $AE::IsTogglePatternAvailableProperty $true),
    (Same $AE::IsSelectionItemPatternAvailableProperty $true), (Same $AE::IsExpandCollapsePatternAvailableProperty $true),
    (Same $AE::ControlTypeProperty ([System.Windows.Automation.ControlType]::Edit)), (Same $AE::ControlTypeProperty ([System.Windows.Automation.ControlType]::Document)))
$allowed = @((Same $AE::IsEnabledProperty $true), $usable)
# what is in sight, and a page's text fields that are only scrolled away: the search box is often up there
$fields = Any-Of @((Same $AE::ControlTypeProperty ([System.Windows.Automation.ControlType]::Edit)), (Same $AE::ControlTypeProperty ([System.Windows.Automation.ControlType]::ComboBox)))
$seen = All-Of ($allowed + @((Any-Of @((Same $AE::IsOffscreenProperty $false), (All-Of @((Same $AE::IsScrollItemPatternAvailableProperty $true), $fields))))))
$every = All-Of $allowed

function Get-Pattern($e, $pattern) { $p = $null; if ($e.TryGetCurrentPattern($pattern, [ref]$p)) { $p } }
# once a password field, always one: a page's "Show" makes ordinary text of it. (What has no identity can't be looked up)
function Is-Secret($e, $now) { try { if ($now) { $secret[$e] = $true }; $secret[$e] } catch { $now } }
# a label around a password field has its dots in it, as many as there are letters: one will do
function Short($s, $n) { $s = ("$s" -replace '\s+', ' ' -replace '(\u2022)+', '$1').Trim(); if ($s.Length -gt $n) { $s.Substring(0, $n) } else { $s } }

function List-Things($q) {
    $found.Clear()
    $root = $AE::FromHandle([IntPtr][long]$q.window)
    $cache = New-Object System.Windows.Automation.CacheRequest
    $switch = [System.Windows.Automation.TogglePattern]::ToggleStateProperty; $chosen = [System.Windows.Automation.SelectionItemPattern]::IsSelectedProperty
    foreach ($p in $AE::NameProperty, $AE::ControlTypeProperty, $AE::IsKeyboardFocusableProperty, $AE::BoundingRectangleProperty, $AE::IsPasswordProperty, $switch, $chosen) { $cache.Add($p) }
    $scope = $cache.Activate()
    try { $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $(if ($q.hidden) { $every } else { $seen })) } finally { $scope.Dispose() }
    $rows = New-Object System.Collections.ArrayList
    $n = 0
    foreach ($e in $all) {
        $role = $e.Cached.ControlType.ProgrammaticName -replace '^ControlType\.', ''
        $role = switch ($role) { 'Hyperlink' { 'link' } 'TabItem' { 'tab' } default { $role.ToLower() } }
        $name = Short $e.Cached.Name 90
        $value = ''
        try { if (Is-Secret $e $e.Cached.IsPassword) {
            $value = 'only he types here'
            $v = Get-Pattern $e ([System.Windows.Automation.ValuePattern]::Pattern)
            try { if ($v -and $v.Current.Value) { $value = 'filled in' } } catch { }  # that something is in it, never what. Windows may keep even that to itself
            # an old-style one without a label gives what is in it as its name
            if (-not $name -or ($e.Current.NativeWindowHandle -and $name -ne $e.Current.LabeledBy.Current.Name)) { $name = 'text field' }
        }
        elseif ($role -in 'edit', 'document', 'combobox') {
            if (-not $name) { $name = 'text field' }
            if ($role -eq 'document' -and -not $e.Cached.IsKeyboardFocusable) { continue }
            $v = Get-Pattern $e ([System.Windows.Automation.ValuePattern]::Pattern)
            if ($v) { $value = Short $v.Current.Value 80; if ($role -eq 'document' -and $v.Current.IsReadOnly) { continue } }
            else { $t = Get-Pattern $e ([System.Windows.Automation.TextPattern]::Pattern); if ($t) { $value = Short $t.DocumentRange.GetText(80) 80 } }
        }
        elseif ($e.GetCachedPropertyValue($switch, $true) -is [System.Windows.Automation.ToggleState]) { $value = "$($e.GetCachedPropertyValue($switch))".ToLower() }
        elseif ($e.GetCachedPropertyValue($chosen, $true) -eq $true) { $value = 'selected' }
        } catch { continue }  # it went away while the page was changing
        if (-not $name) { continue }
        $n++
        $found[$n] = @($e, $name)
        $r = $e.Cached.BoundingRectangle  # where it is on the screen: left, top, width, height
        $box = if ($r.IsEmpty) { 0, 0, 0, 0 } else { [int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height }
        [void]$rows.Add(@($n, $role, $name, $value, $box))
        if ($n -ge 300) { break }
    }
    , $rows
}

function Get-Thing($q) {
    $e, $name = $found[[int]$q.n]
    if (-not $e -or $name -ne $q.name -or -not $e.Current.IsEnabled) { throw 'changed' }
    $now = Short $e.Current.Name 90
    if ($now -ne $name -and $name -ne 'text field') { throw 'changed' }
    $e
}

function Press-Thing($q) {
    $e = Get-Thing $q
    if ($q.only_pick) {  # a file that must not be opened
        if (-not ($p = Get-Pattern $e ([System.Windows.Automation.SelectionItemPattern]::Pattern))) { throw 'cannot' }
        $p.Select(); return $true
    }
    # old-style buttons: Invoke would grab the keyboard first, a click message (BM_CLICK) doesn't
    if ($e.Current.NativeWindowHandle -and $e.Current.ClassName -match '^(Button$|WindowsForms10\.BUTTON\.)') {
        if (-not $post::PostMessageW([IntPtr]$e.Current.NativeWindowHandle, 0xF5, [IntPtr]::Zero, [IntPtr]::Zero)) { throw 'cannot' }
    }
    elseif ($p = Get-Pattern $e ([System.Windows.Automation.InvokePattern]::Pattern)) { $p.Invoke() }
    elseif ($p = Get-Pattern $e ([System.Windows.Automation.TogglePattern]::Pattern)) { $p.Toggle() }
    elseif ($p = Get-Pattern $e ([System.Windows.Automation.SelectionItemPattern]::Pattern)) { $p.Select() }
    elseif ($p = Get-Pattern $e ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)) { $p.Expand() }
    else { throw 'cannot' }
    $true
}

# Where a click would really hit it; nothing when something else lies over it.
function Find-Spot($q) {
    $e = Get-Thing $q
    if ($e.Current.IsOffscreen -and ($p = Get-Pattern $e ([System.Windows.Automation.ScrollItemPattern]::Pattern))) { $p.ScrollIntoView(); Start-Sleep -Milliseconds 300 }
    $r = $e.Current.BoundingRectangle
    if ($r.IsEmpty -or $r.Width -lt 2 -or $r.Height -lt 2) { return }
    foreach ($share in @(0.5, 0.5), @(0.15, 0.3), @(0.85, 0.7)) {  # a long link is two lines, with nothing in the middle
        $x = [int][math]::Floor($r.X + $r.Width * $share[0]); $y = [int][math]::Floor($r.Y + $r.Height * $share[1])
        $point = New-Object System.Windows.Point($x, $y)
        # asked twice: a browser's first answer is only a guess, the right one comes a moment later
        $hit = try { [void]$AE::FromPoint($point); Start-Sleep -Milliseconds 60; $AE::FromPoint($point) } catch { $null }
        for ($i = 0; $hit -and $i -lt 15; $i++) {
            if ([System.Windows.Automation.Automation]::Compare($hit, $e)) { return $x, $y }
            # a button of its own inside a row: a click here would press that one
            if ($hit.Current.ControlType -eq [System.Windows.Automation.ControlType]::Button -and (Short $hit.Current.Name 90) -ne $q.name) { break }
            $hit = [System.Windows.Automation.TreeWalker]::RawViewWalker.GetParent($hit)
        }
    }
}

function Type-Thing($q) {
    $e = Get-Thing $q
    if (Is-Secret $e $e.Current.IsPassword) { throw 'password' }
    $v = Get-Pattern $e ([System.Windows.Automation.ValuePattern]::Pattern)
    if ($v -and -not $q.keys -and -not $v.Current.IsReadOnly) {
        try { $e.SetFocus() } catch { }
        $before = $v.Current.Value
        $v.SetValue([string]$q.text)
        foreach ($i in 1..12) {  # a browser takes a moment, and an address bar may complete it
            $now = $v.Current.Value
            if ($now -ne $before -or (Short $now 500) -eq (Short $q.text 500)) { return $true }
            Start-Sleep -Milliseconds 100
        }
    }
    # her click has put the cursor there already; asking for it again can take seconds
    foreach ($i in 1..3) { if ($e.Current.HasKeyboardFocus) { return $false }; Start-Sleep -Milliseconds 30 }
    $e.SetFocus()
    $false
}

function Scroll-Window($q) {
    $root = $AE::FromHandle([IntPtr][long]$q.window)
    $best = $null; $size = 0
    foreach ($e in $root.FindAll([System.Windows.Automation.TreeScope]::Subtree, (Same $AE::IsScrollPatternAvailableProperty $true))) {
        $p = Get-Pattern $e ([System.Windows.Automation.ScrollPattern]::Pattern)
        $r = $e.Current.BoundingRectangle
        if ($p -and $p.Current.VerticallyScrollable -and -not $r.IsEmpty -and $r.Width * $r.Height -gt $size) { $best = $p; $size = $r.Width * $r.Height }
    }
    if (-not $best) { return $false }
    $best.ScrollVertical($(if ($q.down) { [System.Windows.Automation.ScrollAmount]::LargeIncrement } else { [System.Windows.Automation.ScrollAmount]::LargeDecrement }))
    $true
}

while ($null -ne ($line = [Console]::In.ReadLine())) {
    try {
        $q = $line | ConvertFrom-Json
        $ok = switch ($q.op) { 'list' { List-Things $q } 'press' { Press-Thing $q } 'spot' { Find-Spot $q } 'type' { Type-Thing $q } 'scroll' { Scroll-Window $q } default { throw 'cannot' } }
        if ($q.op -eq 'list') { $ok = @($ok) }
        $answer = @{ ok = $ok }
    } catch { $answer = @{ error = $(if ("$_" -match '^(changed|password)') { $matches[1] } else { 'cannot' }) } }
    $json = ConvertTo-Json $answer -Compress -Depth 5
    [Console]::Out.WriteLine([regex]::Replace($json, '[^\x20-\x7e]', { param($m) '\u{0:x4}' -f [int][char]$m.Value }))
    [Console]::Out.Flush()
}

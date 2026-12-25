# Builds client/lib/deskmate_ui.dll, the window of Deskmate.pyw. Only needed after a change in rust/src. Pass -Test to run the Rust tests too.
[CmdletBinding()]
param(
    [switch] $Test,
    [string] $Ndk = $env:ANDROID_NDK_HOME,
    [string] $TargetDir = (Join-Path $PSScriptRoot 'target')
)

$ErrorActionPreference = 'Stop'

function Find-DllTool {
    $relative = 'toolchains\llvm\prebuilt\windows-x86_64\bin\llvm-dlltool.exe'
    if ($Ndk) {
        return (Get-Item -LiteralPath (Join-Path $Ndk $relative)).FullName
    }
    $tool = Get-Command llvm-dlltool.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($tool) { return $tool.Source }

    $roots = @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT, "$env:LOCALAPPDATA\Android\Sdk")
    foreach ($root in $roots) {
        if (!$root) { continue }
        $versions = Get-ChildItem -LiteralPath (Join-Path $root 'ndk') -Directory -ErrorAction SilentlyContinue
        foreach ($version in ($versions | Sort-Object LastWriteTime -Descending)) {
            $candidate = Join-Path $version.FullName $relative
            if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
        }
    }
    throw 'Install LLVM or pass -Ndk with the path to an Android NDK containing llvm-dlltool.exe.'
}

$originalPath = $env:Path
$originalFlags = $env:CARGO_ENCODED_RUSTFLAGS
try {
    if (!(Get-Command cargo.exe -CommandType Application -ErrorAction SilentlyContinue)) {
        $cargoRoot = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { "$env:USERPROFILE\.cargo" }
        $env:Path = "$cargoRoot\bin;$env:Path"
    }
    # No folder names of this PC in the library.
    $flags = @("--remap-path-prefix=$env:USERPROFILE=~", "--remap-path-prefix=$(Split-Path $PSScriptRoot)=deskmate")
    $toolchain = (rustc.exe -vV | Select-String '^host: (.+)$').Matches.Groups[1].Value
    if ($toolchain -eq 'x86_64-pc-windows-gnu') {
        # Use matching LLVM tools. Mixing LLVM import libraries with GNU ld can
        # leave Windows API entries unresolved even when linking succeeds.
        $sysroot = rustc.exe --print sysroot
        $linker = Get-Item -LiteralPath "$sysroot\lib\rustlib\$toolchain\bin\rust-lld.exe"
        $dlltool = Find-DllTool
        $flags += "-Cdlltool=$dlltool", "-Clinker=$($linker.FullName)", '-Clinker-flavor=ld.lld'
    } elseif ($toolchain -notlike '*-pc-windows-msvc') {
        throw "Use a Windows MSVC or x86_64-pc-windows-gnu Rust toolchain. Found $toolchain."
    }
    # Cargo's encoded form also works when paths contain spaces.
    $env:CARGO_ENCODED_RUSTFLAGS = $flags -join [char]31

    $options = @('--release', '--locked', '--manifest-path', "$PSScriptRoot\Cargo.toml", '--target-dir', $TargetDir)
    $loader = $null
    cargo.exe build @options --message-format=json-render-diagnostics | ForEach-Object {
        if ($_ -match 'build-script-executed' -and $_ -match 'webview2-com-sys') {
            $build = $_ | ConvertFrom-Json
            $loader = Join-Path $build.out_dir 'x64\WebView2Loader.dll'
        }
    }
    if ($LASTEXITCODE -ne 0) { throw 'The build failed.' }
    $release = Join-Path $TargetDir 'release'
    if (!$loader) { throw 'Cargo did not report the WebView2 loader location.' }
    $env:Path = "$(Split-Path $loader);$env:Path"
    if ($Test) {
        cargo.exe test @options --lib
        if ($LASTEXITCODE -ne 0) { throw 'The tests failed.' }
    }
    $library = Join-Path (Split-Path $PSScriptRoot) 'client\lib'
    New-Item -ItemType Directory -Force -Path $library | Out-Null
    Copy-Item -LiteralPath (Join-Path $release 'deskmate_ui.dll'), $loader -Destination $library -Force
    Get-ChildItem -LiteralPath $library | Select-Object -ExpandProperty FullName
} finally {
    $env:Path = $originalPath
    $env:CARGO_ENCODED_RUSTFLAGS = $originalFlags
}

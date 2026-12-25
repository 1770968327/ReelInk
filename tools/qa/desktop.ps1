# Run PowerShell 7 with UIAutomationClient to access desktop UI Automation on Windows.
param([int]$Runs=5,[string]$Work='.build\desktop-test')
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.IO.Compression.FileSystem
$root = (Get-Location).Path
$folder = [IO.Path]::GetFullPath((Join-Path $root $Work))
if (!$folder.StartsWith((Join-Path $root '.build\'))) {throw 'Use a new folder inside .build'}
$version = (Get-Content -LiteralPath (Join-Path $root 'package.json') -Raw | ConvertFrom-Json).version
if ($version -notmatch '^\d+\.\d+\.\d+$') {throw 'Unexpected version'}
$packages=@{
    $version="release\$version\packages\LiteSave-$version-x64-portable.zip"
}
$profiles=@{}
foreach ($label in $packages.Keys){
    $dest=Join-Path $folder $label
    $archive=Join-Path $root $packages[$label]
    $digest=(Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
    $marker=Join-Path $dest 'qa.txt'
    if(!(Test-Path -LiteralPath $dest)){
        [System.IO.Compression.ZipFile]::ExtractToDirectory($archive,$dest)
        Set-Content -LiteralPath $marker -Value $digest -Encoding ASCII
    }
    if ((Get-Content -LiteralPath $marker -Raw).Trim() -ne $digest) {throw 'Choose a fresh test directory for updated build.'}
    $dir=Join-Path $dest 'LiteSave'
    if (!(Test-Path -LiteralPath (Join-Path $dir 'portable.flag'))){throw 'Portable archive required'}
    $profiles[$label]=$dir
}
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--force-renderer-accessibility --disable-background-networking'
$readyText=-join ([char[]](0x5F15,0x64CE,0x5C31,0x7EEA))
$ready=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty,$readyText)
$timings=@()
function Measure-LiteSaveStart([string]$label){
    $dir=$profiles[$label]
    $exe=Join-Path $dir 'LiteSave.exe'
    $env:WEBVIEW2_USER_DATA_FOLDER=Join-Path (Split-Path $dir) 'QA-WebView'
    $watch=[System.Diagnostics.Stopwatch]::StartNew()
    $process=Start-Process -FilePath $exe -WorkingDirectory $dir -WindowStyle Hidden -PassThru
    try{
        do{
            if ($process.HasExited -or $watch.ElapsedMilliseconds -gt 20000){throw "No test window for $label"}
            Start-Sleep -Milliseconds 12
            $idProcess=Get-Process -Id $process.Id -ErrorAction Stop
            $hwnd=$idProcess.MainWindowHandle
        } while ($hwnd -eq 0 -or $idProcess.MainWindowTitle -notlike '*LiteSave*')
        $shown=$watch.ElapsedMilliseconds
        do{
            $current=(Get-Process -Id $process.Id).MainWindowHandle
            $match=$null
            if ($current -ne 0) {
                try {
                    $win=[System.Windows.Automation.AutomationElement]::FromHandle($current)
                    $match=$win.FindFirst([System.Windows.Automation.TreeScope]::Descendants,$ready)
                } catch [System.Windows.Automation.ElementNotAvailableException] { $match=$null }
            }
            if($null -ne $match){break}
            if($watch.ElapsedMilliseconds -gt 18000){
                $all=$win.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
                Write-Host (($all | Select-Object -First 30 | ForEach-Object {$_.Current.Name}) -join ' | ')
                throw "No engine ready label for $label"
            }
            Start-Sleep -Milliseconds 15
        }while($true)
        $elapsed=$watch.ElapsedMilliseconds
        Write-Host "$label window $shown ms, engine status $elapsed ms"
        [PSCustomObject]@{version=$label;window_ms=$shown;status_ms=$elapsed}
    }finally{
        if(!$process.HasExited){
            $owned=Get-Process -Id $process.Id
            if($owned.Path -ne $exe){throw 'Test path mismatch'}
            [void]$owned.CloseMainWindow()
            if(!$process.WaitForExit(10000)){throw 'Test instance is still running'}
        }
        $process.Dispose()
        Start-Sleep -Milliseconds 1000
    }
}
# Exclude the first run from the regular launch statistics.
for ($i=0;$i -le $Runs;$i++){
    foreach ($label in $packages.Keys){
        $timings+=Measure-LiteSaveStart $label
        $timings|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $folder 'timings.json') -Encoding ASCII
    }
}

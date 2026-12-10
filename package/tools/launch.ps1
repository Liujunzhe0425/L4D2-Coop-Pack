param(
    [ValidateSet('FullHost','FullGuest','PluginsHost','PluginsGuest')][string]$Profile='FullHost',
    [ValidateSet('Install','Resume','Restore','Vanilla','VerifyPackage')][string]$Action='Install',
    [string]$Snapshot,
    [string]$IsolatedGame,
    [switch]$ConfirmReset
)
$ErrorActionPreference='Stop'
$env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules')
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$pack=Split-Path -Parent $PSScriptRoot
function Get-ReleaseSha256([string]$file) {
    $stream=[IO.File]::OpenRead($file)
    try {
        $algo=[Security.Cryptography.SHA256]::Create()
        try { return [BitConverter]::ToString($algo.ComputeHash($stream)).Replace('-','').ToLowerInvariant() }
        finally { $algo.Dispose() }
    } finally { $stream.Dispose() }
}
function Assert-LocalPath([string]$path) {
    $item=Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    if(-not $item){$parent=Split-Path -Parent $path;if($parent){Assert-LocalPath $parent};return}
    if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw "安装路径包含符号链接或目录联接，请换一个普通文件夹重试：$path"}
    if($item.PSIsContainer){$parent=$item.Parent}else{$parent=$item.Directory}
    while($parent){if($parent.Attributes -band [IO.FileAttributes]::ReparsePoint){throw "路径中包含符号链接或目录联接：$parent"};$parent=$parent.Parent}
}
Assert-LocalPath $pack
$set=@{'SHA256SUMS.txt'=$true}
foreach($entry in [IO.File]::ReadAllLines((Join-Path $pack 'SHA256SUMS.txt'),[Text.Encoding]::UTF8)){
    if($entry -notmatch '^(?<hash>[a-f0-9]{64})  (?<name>.+)$'){throw '配置包校验清单损坏，请重新下载安装器。'}
    $name=$Matches.name;$hash=$Matches.hash
    $file=[IO.Path]::GetFullPath((Join-Path $pack $name))
    if(-not $file.StartsWith([IO.Path]::GetFullPath($pack)+'\',[StringComparison]::OrdinalIgnoreCase) -or $name.Contains(':') -or $set.ContainsKey($name)){throw '配置包校验路径异常，请重新下载安装器。'}
    Assert-LocalPath $file
    if((Get-ReleaseSha256 $file) -ne $hash){throw "配置包文件校验失败（$name），请重新下载后再试。"}
    $set[$name]=$true
}
function Test-Extracted([string]$dir){
    foreach($item in Get-ChildItem -LiteralPath $dir -Force){
        if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw "请将配置包 ZIP 解压到一个全新的空目录。"}
        if($item.PSIsContainer){Test-Extracted $item.FullName;continue}
        $rel=$item.FullName.Substring($pack.Length+1).Replace('\','/')
        if(-not $set.ContainsKey($rel)){throw "解压目录中混入了额外文件（$rel），请将配置包 ZIP 解压到新的空目录后再试。"}
    }
}
Test-Extracted $pack
if ($Action -in @('Install','Resume') -and -not $env:L4D_VERIFIED_RELEASE) {
    [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
    $headers=@{'User-Agent'='L4D2-Coop-Pack-Installer';'Cache-Control'='no-cache'}
    $nonce=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    try {
        $rel=Invoke-RestMethod -TimeoutSec 20 -Headers $headers -Uri "https://api.github.com/repos/Liujunzhe0425/L4D2-Coop-Pack/releases/latest?t=$nonce"
        $tag=[string]$rel.tag_name
        if ($tag -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*$'){throw 'GitHub 正式版标签无效。'}
    } catch {
        $base='https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/'
        $address=$base+'latest?t='+$nonce
        $req=[Net.HttpWebRequest]::Create($address)
        $req.AllowAutoRedirect=$false
        $req.UserAgent='L4D2-Coop-Pack-Installer'
        $req.Timeout=20000
        $req.Headers['Cache-Control']='no-cache'
        $response=$req.GetResponse()
        try {
            if ([int]$response.StatusCode -notin @(301,302,303,307,308)) {throw 'GitHub 未返回正式版标签重定向。'}
            $redirect=[Uri]::new([Uri]$address,[string]$response.Headers['Location'])
            $tagPrefix=$base+'tag/'
            if (!$redirect.AbsoluteUri.StartsWith($tagPrefix,[StringComparison]::Ordinal)){throw 'GitHub 正式版重定向路径异常。'}
            $tag=$redirect.AbsoluteUri.Substring($tagPrefix.Length)
            if ($tag -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*$'){throw 'GitHub 正式版标签无效。'}
        } finally {$response.Dispose()}
    }
    $uri="https://raw.githubusercontent.com/Liujunzhe0425/L4D2-Coop-Pack/$tag/package/SHA256SUMS.txt"
    $wc=New-Object Net.WebClient
    try {$bytes=$wc.DownloadData($uri)} finally {$wc.Dispose()}
    $digest=[Security.Cryptography.SHA256]::Create()
    try {$want=[BitConverter]::ToString($digest.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()} finally {$digest.Dispose()}
    if ($want -ne (Get-ReleaseSha256 (Join-Path $pack 'SHA256SUMS.txt'))){throw '此配置包与最新正式版不一致。请双击根目录安装器取得最新版。'}
}
$runtimeHash='51ec4c741212f9488d678033bd2c8a67fc27cf7d36abffee7cb9f4481c9fb52b'
$cache=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'L4D2-Coop-Pack'
Assert-LocalPath $cache
[void][IO.Directory]::CreateDirectory($cache)
$zip=Join-Path $cache 'python-3.13.12-embed-win32.zip'
$tmpName='l4d2-runtime-'+[guid]::NewGuid().ToString('N')
$folder=Join-Path ([IO.Path]::GetTempPath()) $tmpName
if(Test-Path -LiteralPath $folder){throw '临时运行目录已存在，请稍后重试。'}
Assert-LocalPath $zip
Assert-LocalPath ([IO.Path]::GetTempPath())
Assert-LocalPath (Join-Path $cache 'runtime.lock')
$lock=[IO.File]::Open((Join-Path $cache 'runtime.lock'),'OpenOrCreate','ReadWrite','None')
try {
    if (-not (Test-Path -LiteralPath $zip) -or (Get-ReleaseSha256 $zip) -ne $runtimeHash) {
        [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
        $tmp=$zip+'.'+[guid]::NewGuid().ToString('N')+'.download'
        Write-Host '安装：首次运行正在准备内置运行环境（约 10 MB）...'
        try {
            (New-Object Net.WebClient).DownloadFile('https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-win32.zip',$tmp)
            if((Get-ReleaseSha256 $tmp) -ne $runtimeHash){ throw '内置运行环境校验不通过，请检查网络后重新运行安装器。'}
            if (Test-Path -LiteralPath $zip) {
                $existing=Get-Item -LiteralPath $zip -Force
                if (-not ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint)) { $existing.IsReadOnly=$false }
            }
            Move-Item -LiteralPath $tmp -Destination $zip -Force
        } catch {
            throw ("下载内置运行环境失败，请检查网络连接后重新运行安装器。`n" + $_.Exception.Message)
        } finally {
            if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
        }
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive=[IO.Compression.ZipFile]::OpenRead($zip)
    try {
        foreach($item in $archive.Entries){
            if(-not $item.Name){continue}
            $file=[IO.Path]::GetFullPath((Join-Path $folder $item.FullName))
            if(-not $file.StartsWith([IO.Path]::GetFullPath($folder)+'\',[StringComparison]::OrdinalIgnoreCase)){throw '内置运行环境压缩包路径异常。'}
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($file))
            [IO.Compression.ZipFileExtensions]::ExtractToFile($item,$file,$true)
        }
    } finally {$archive.Dispose()}
    $arguments=@()
    if($Action -eq 'VerifyPackage'){$arguments+='--check-package'}
    elseif($Action -eq 'Vanilla'){$arguments+='--vanilla'}
    elseif($Action -eq 'Restore'){$arguments+='--restore'; if($Snapshot){$arguments+=@('--snapshot',$Snapshot)}}
    else{
        if($Profile -like 'Plugins*'){$arguments+='--plugins-only'}
        if($Profile -like '*Guest'){$arguments+='--guest'}
        if($Action -eq 'Resume'){$arguments+='--resume'}
        if($ConfirmReset){$arguments+='--confirm-reset'}
        if($IsolatedGame){$arguments+=@('--isolated-game',$IsolatedGame)}
    }
    & (Join-Path $folder 'python.exe') -I -S -B -X utf8 (Join-Path $PSScriptRoot 'run.py') --pack $pack @arguments
    if($LASTEXITCODE -ne 0){throw "操作未完成（退出码 $LASTEXITCODE）。"}
} finally {
    $lock.Dispose()
    if (Test-Path -LiteralPath $folder) {
        $full=(Resolve-Path -LiteralPath $folder).ProviderPath
        if ([IO.Path]::GetFileName($full) -eq $tmpName -and [IO.Path]::GetFullPath($full) -eq [IO.Path]::GetFullPath((Join-Path ([IO.Path]::GetTempPath()) $tmpName))) { Remove-Item -LiteralPath $full -Recurse -Force }
    }
}
exit 0

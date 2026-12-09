@echo off
setlocal
set "L4D_INSTALLER=%~f0"
set "L4D_ACTION="
if /i "%~1"=="--full-host" set "L4D_ACTION=host"
if /i "%~1"=="--full-guest" set "L4D_ACTION=guest"
set "L4D_ACCEPT_RESET="
if /i "%~2"=="--confirm-reset" set "L4D_ACCEPT_RESET=1"
if defined L4D_ACCEPT_RESET set "L4D_AUTOMATED=1"
if /i "%~1"=="--vanilla" set "L4D_ACTION=vanilla"
if /i "%~1"=="--restore" set "L4D_ACTION=restore"
if /i "%~1"=="--check-package" set "L4D_ACTION=check"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -Command "$env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules'); $t=[IO.File]::ReadAllText($env:L4D_INSTALLER,[Text.Encoding]::UTF8); $mark='# POWERSHELL ENTRY'; $body=$t.Substring($t.LastIndexOf($mark,[StringComparison]::Ordinal)+$mark.Length); & ([ScriptBlock]::Create($body))"
set "result=%errorlevel%"
if not defined L4D_AUTOMATED pause
exit /b %result%
# POWERSHELL ENTRY
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
$apiUrl='https://api.github.com/repos/Liujunzhe0425/L4D2-Coop-Pack/releases/latest'
$rawRoot='https://raw.githubusercontent.com/Liujunzhe0425/L4D2-Coop-Pack/'
$allowedDownloadPrefix='https://github.com/Liujunzhe0425/L4D2-Coop-Pack/releases/'

function Get-FileSha256($file) {
    if (-not [IO.File]::Exists($file)) { throw "找不到文件：$file" }
    $stream=[IO.File]::OpenRead($file)
    try {
        $algo=[Security.Cryptography.SHA256]::Create()
        try { return [BitConverter]::ToString($algo.ComputeHash($stream)).Replace('-','').ToLowerInvariant() }
        finally { $algo.Dispose() }
    } finally { $stream.Dispose() }
}

function Fetch-Text($url,$accept) {
    $lastErr=$null
    for ($attempt=1; $attempt -le 2; $attempt++) {
        $wc=New-Object Net.WebClient
        try {
            $wc.Encoding=[Text.Encoding]::UTF8
            $wc.Headers.Add('User-Agent','L4D2-Coop-Pack-Installer')
            $wc.Headers.Add('Cache-Control','no-cache')
            $wc.Headers.Add('Pragma','no-cache')
            if ($accept) { $wc.Headers.Add('Accept',$accept) }
            return $wc.DownloadString($url)
        } catch {
            $lastErr=$_
            if ($attempt -lt 2) { Start-Sleep -Seconds 2 }
        } finally { $wc.Dispose() }
    }
    throw $lastErr
}

function Get-RedirectTag {
    $address=$allowedDownloadPrefix+'latest?t='+[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    $req=[Net.HttpWebRequest]::Create($address)
    $req.AllowAutoRedirect=$false
    $req.UserAgent='L4D2-Coop-Pack-Installer'
    $req.Timeout=20000
    $req.Headers['Cache-Control']='no-cache'
    $req.Headers['Pragma']='no-cache'
    $response=$req.GetResponse()
    try {
        if ([int]$response.StatusCode -notin @(301,302,303,307,308)) {throw 'GitHub 未返回正式版标签重定向。'}
        $redirect=[Uri]::new([Uri]$address,[string]$response.Headers['Location'])
        $tagPrefix=$allowedDownloadPrefix+'tag/'
        if (-not $redirect.AbsoluteUri.StartsWith($tagPrefix,[StringComparison]::Ordinal)) {throw 'GitHub 正式版重定向路径异常。'}
        $tag=$redirect.AbsoluteUri.Substring($tagPrefix.Length)
        if($tag -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*$'){throw 'GitHub 正式版标签无效。'}
        return $tag
    } finally {$response.Dispose()}
}

function Resolve-LatestPack() {
    $errors=@()
    # Tier 1: GitHub Releases Latest API (returns tag_name, browser_download_url, and server-verified sha256 digest)
    try {
        $raw=Fetch-Text ($apiUrl+'?t='+[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()) 'application/vnd.github+json'
        $rel=$raw | ConvertFrom-Json
        $asset=$rel.assets | Where-Object { $_.name -eq 'L4D2-Coop-Pack.zip' } | Select-Object -First 1
        $tag=[string]$rel.tag_name
        $pinnedAsset=$allowedDownloadPrefix+'download/'+$tag+'/L4D2-Coop-Pack.zip'
        if ($tag -match '^[A-Za-z0-9][A-Za-z0-9._-]*$' -and $asset -and $asset.browser_download_url -ceq $pinnedAsset -and ($asset.digest -match '^sha256:([a-fA-F0-9]{64})$')) {
            return [pscustomobject]@{
                Tag=[string]$rel.tag_name
                Url=[string]$asset.browser_download_url
                Sha=$Matches[1].ToLowerInvariant()
            }
        }
        $errors+='API 响应缺少配置包校验摘要'
    } catch {
        $errors+=$_.Exception.Message
    }
    # Tier 2: GitHub raw RELEASE-SHA256.txt fallback (no API rate limit)
    try {
        $tag=Get-RedirectTag
        $rawShaUrl=$rawRoot+$tag+'/RELEASE-SHA256.txt'
        $txt=Fetch-Text ($rawShaUrl+'?t='+[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()) $null
        foreach ($line in ($txt -split "`r?`n")) {
            if ($line.Trim() -match '^([a-fA-F0-9]{64})\s+\*?L4D2-Coop-Pack\.zip$') {
                return [pscustomobject]@{
                    Tag=$tag
                    Url=$allowedDownloadPrefix+'download/'+$tag+'/L4D2-Coop-Pack.zip'
                    Sha=$Matches[1].ToLowerInvariant()
                }
            }
        }
        $errors+='RELEASE-SHA256.txt 中未找到 L4D2-Coop-Pack.zip 校验行'
    } catch {
        $errors+=$_.Exception.Message
    }
    return [pscustomobject]@{ Tag=$null; Url=$null; Sha=$null; Error=($errors -join '；') }
}

function Download-Pack($dest,$url,$sha,$tag) {
    $tmp=$dest+'.'+[guid]::NewGuid().ToString('N')+'.download'
    Write-Host "安装：正在从 GitHub 自动下载配置包 L4D2-Coop-Pack.zip（$tag）..."
    try {
        $lastErr=$null
        for ($attempt=1; $attempt -le 3; $attempt++) {
            $wc=New-Object Net.WebClient
            try {
                $wc.Headers.Add('User-Agent','L4D2-Coop-Pack-Installer')
                $wc.DownloadFile($url,$tmp)
                $lastErr=$null
                break
            } catch {
                $lastErr=$_
                if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
                if ($attempt -lt 3) { Start-Sleep -Seconds ($attempt * 2) }
            } finally { $wc.Dispose() }
        }
        if ($lastErr) {
            throw ("安装：自动下载配置包失败，请检查网络连接（访问 GitHub 较慢时请开启加速或代理），也可手动下载最新版 L4D2-Coop-Pack.zip 放到安装器同目录后重试。`n原因：" + $lastErr.Exception.Message)
        }
        if ((Get-FileSha256 $tmp) -ne $sha.ToLowerInvariant()) {
            throw '安装：下载的配置包校验不通过（传输可能损坏），请检查网络后重新双击安装器重试。'
        }
        if (Test-Path -LiteralPath $dest) {
            $existing=Get-Item -LiteralPath $dest -Force
            if (-not ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint)) { $existing.IsReadOnly=$false }
        }
        Move-Item -LiteralPath $tmp -Destination $dest -Force
        Write-Host "安装：配置包已更新并校验通过：$dest"
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
    }
}

function Extract-Checked($archive,$folder) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $base=[IO.Path]::GetFullPath($folder)+[IO.Path]::DirectorySeparatorChar
    $z=[IO.Compression.ZipFile]::OpenRead($archive)
    try {
        foreach ($e in $z.Entries) {
            $target=[IO.Path]::GetFullPath([IO.Path]::Combine($base,$e.FullName))
            if (-not $target.StartsWith($base,[StringComparison]::OrdinalIgnoreCase) -or $e.FullName.Contains(':')) {throw '配置包路径异常，请重新下载配置包。'}
            if (-not $e.Name) {continue}
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
            [IO.Compression.ZipFileExtensions]::ExtractToFile($e,$target,$true)
        }
    } finally {$z.Dispose()}
}

try {
    $homeDir=Split-Path -Parent $env:L4D_INSTALLER
    $env:L4D_INSTALLER_DIR=$homeDir
    $work=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'L4D2-Coop-Pack'
    [void][IO.Directory]::CreateDirectory($work)
    $lock=[IO.File]::Open((Join-Path $work 'installer.lock'),'OpenOrCreate','ReadWrite','None')

    $mode='FullHost'; $action='Install'
    if ($env:L4D_ACTION -eq 'check') {
        $action='VerifyPackage'
    } elseif ($env:L4D_ACTION -eq 'host') {
        $mode='FullHost'
    } elseif ($env:L4D_ACTION -eq 'guest') {
        $mode='FullGuest'
    } elseif ($env:L4D_ACTION -eq 'vanilla') {
        $action='Vanilla'
    } elseif ($env:L4D_ACTION -eq 'restore') {
        $action='Restore'
    } else {
        Write-Host "`n求生之路2 整合包安装器"
        Write-Host '1　安装：全套 + 八人房主（默认）'
        Write-Host '2　安装：全套，仅加入别人的房间'
        Write-Host '3　从备份恢复整合包配置前的初始状态'
        Write-Host '4　恢复纯净原版（清空所有模组、个人配置及工坊订阅）'
        $choice=Read-Host '请选择 1–4，直接回车默认选 1'
        switch ($choice) {
            '' {} '1' {} '2' {$mode='FullGuest'}
            '3' {$action='Restore'} '4' {$action='Vanilla'}
            default {throw '输入无效，请重新运行安装器并输入数字 1、2、3 或 4。'}
        }
    }

    Write-Host '安装：正在检查 GitHub 最新正式版信息...'
    $latest=Resolve-LatestPack
    $archive=$null
    if ($latest.Sha) {
        foreach ($candName in @('L4D2-Coop-Pack.zip','求生之路整合包配置包.zip')) {
            $cand=Join-Path $homeDir $candName
            if ((Test-Path -LiteralPath $cand -PathType Leaf) -and ((Get-FileSha256 $cand) -eq $latest.Sha)) {
                $archive=$cand
                Write-Host "安装：发布件校验通过（$($latest.Tag)）。"
                break
            }
        }
        if (-not $archive) {
            $archive=Join-Path $homeDir 'L4D2-Coop-Pack.zip'
            if (Test-Path -LiteralPath $archive -PathType Leaf) {
                Write-Host "安装：检测到整合包有新版本（$($latest.Tag)）或旧包校验不符，正在取得正式发布件..."
            }
            Download-Pack $archive $latest.Url $latest.Sha $latest.Tag
        }
    } elseif ($action -in @('Restore','Vanilla')) {
        foreach ($candName in @('L4D2-Coop-Pack.zip','求生之路整合包配置包.zip')) {
            $cand=Join-Path $homeDir $candName
            if (Test-Path -LiteralPath $cand -PathType Leaf) {
                $archive=$cand
                Write-Host "提示：当前无法连接 GitHub，将使用同目录本地配置包执行恢复操作：$candName"
                break
            }
        }
        if (-not $archive) {
            throw ("无法确认 GitHub 最新正式发布件，且同目录缺少本地配置包，请检查网络后重试。" + $latest.Error)
        }
    } else {
        throw ("无法确认 GitHub 最新正式发布件，请检查网络后重试。" + $latest.Error)
    }

    $tmpName='l4d2-release-'+[guid]::NewGuid().ToString('N')
    $build=Join-Path ([IO.Path]::GetTempPath()) $tmpName
    if(Test-Path -LiteralPath $build){throw '临时解压目录已存在，请稍后重试。'}
    Extract-Checked $archive $build
    $env:L4D_VERIFIED_RELEASE=$latest.Tag
    $acceptReset=($action -eq 'Install' -and $env:L4D_ACCEPT_RESET -eq '1')
    & (Join-Path $build 'tools\launch.ps1') -Profile $mode -Action $action -ConfirmReset:$acceptReset
    if (-not $? -or $LASTEXITCODE -ne 0) {throw '操作未成功完成，请查看上方错误。'}
    exit 0
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
} finally {
    if ($lock) {$lock.Dispose()}
    if ($build -and (Test-Path -LiteralPath $build)) {
        $full=(Resolve-Path -LiteralPath $build).ProviderPath
        if ([IO.Path]::GetFileName($full) -eq $tmpName -and [IO.Path]::GetFullPath($full) -eq [IO.Path]::GetFullPath((Join-Path ([IO.Path]::GetTempPath()) $tmpName))) { Remove-Item -LiteralPath $full -Recurse -Force }
    }
}

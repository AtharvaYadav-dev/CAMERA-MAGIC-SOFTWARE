@echo off
setlocal EnableDelayedExpansion

set SERVICE_NAME=rtsp-simple-server
set EXE_PATH=%~dp0WinSW-x64.exe
set PERMISSION_EXE=%~dp0filePermissionsSetup.exe

echo =============================================
echo Installing %SERVICE_NAME% as a Windows service
echo =============================================

:: Install service
call "%EXE_PATH%" install

:: Start the service
net start %SERVICE_NAME%

echo Service started successfully.

echo =============================================
echo Adding Firewall Rules
echo =============================================

:: ===========================
:: Port Range 65000–65535
:: ===========================
echo Adding TCP port range 65000-65535...
netsh advfirewall firewall add rule name="InfraView_TCP" ^
    dir=in action=allow protocol=TCP localport=65000-65535

echo Adding UDP port range 65000-65535...
netsh advfirewall firewall add rule name="InfraView_UDP" ^
    dir=in action=allow protocol=UDP localport=65000-65535

:: ===========================
:: Specific Ports
:: ===========================
echo Adding specific TCP ports 8554, 554, 8889...
netsh advfirewall firewall add rule name="InfraView_8554_TCP" ^
    dir=in action=allow protocol=TCP localport=8554

netsh advfirewall firewall add rule name="InfraView_554_TCP" ^
    dir=in action=allow protocol=TCP localport=554

netsh advfirewall firewall add rule name="InfraView_8889_TCP" ^
    dir=in action=allow protocol=TCP localport=8889

echo Adding specific UDP ports 8554, 554, 8889...
netsh advfirewall firewall add rule name="InfraView_8554_UDP" ^
    dir=in action=allow protocol=UDP localport=8554

netsh advfirewall firewall add rule name="InfraView_554_UDP" ^
    dir=in action=allow protocol=UDP localport=554

netsh advfirewall firewall add rule name="InfraView_8889_UDP" ^
    dir=in action=allow protocol=UDP localport=8889

echo Firewall rules added successfully.

echo =============================================
echo Running filePermissionsSetup.exe
echo =============================================
start "" "%PERMISSION_EXE%"

:: ==========================================
:: SAFE APPEND GStreamer PATHS (NO DUPLICATE)
:: ==========================================

set "GST_BIN=%~dp0gstreamer\1.0\msvc_x86_64\bin"
set "GST_LIB=%~dp0gstreamer\1.0\msvc_x86_64\lib"
set "GST_GST=%~dp0gstreamer\1.0\msvc_x86_64\lib\gstreamer-1.0"

echo =============================================
echo Backing up existing PATH values...
echo =============================================

:: Backup System PATH
powershell -NoProfile -Command ^
"$sys=[Environment]::GetEnvironmentVariable('Path','Machine'); ^
Set-Content -Path '%~dp0SystemPath_Backup.txt' -Value $sys"

:: Backup User PATH
powershell -NoProfile -Command ^
"$usr=[Environment]::GetEnvironmentVariable('Path','User'); ^
Set-Content -Path '%~dp0UserPath_Backup.txt' -Value $usr"

echo PATH backup saved in script directory.

echo =============================================
echo Updating System PATH safely...
echo =============================================

powershell -NoProfile -ExecutionPolicy Bypass ^
"$paths=@('%GST_BIN%','%GST_LIB%','%GST_GST%'); ^
$envPath=[Environment]::GetEnvironmentVariable('Path','Machine'); ^
if(-not $envPath){$envPath=''}; ^
$current=@(); ^
if($envPath -ne ''){$current=$envPath.Split(';')}; ^
foreach($p in $paths){ ^
    $exists=$false; ^
    foreach($c in $current){ ^
        if($c.Trim().ToLower() -eq $p.Trim().ToLower()){ ^
            $exists=$true; ^
        } ^
    }; ^
    if(-not $exists){ ^
        if($envPath -eq ''){ ^
            $envPath=$p ^
        } else { ^
            $envPath+=';'+$p ^
        } ^
    } ^
}; ^
[Environment]::SetEnvironmentVariable('Path',$envPath,'Machine')"

echo System PATH updated.

echo =============================================
echo Updating User PATH safely...
echo =============================================

powershell -NoProfile -ExecutionPolicy Bypass ^
"$paths=@('%GST_BIN%','%GST_LIB%','%GST_GST%'); ^
$envPath=[Environment]::GetEnvironmentVariable('Path','User'); ^
if(-not $envPath){$envPath=''}; ^
$current=@(); ^
if($envPath -ne ''){$current=$envPath.Split(';')}; ^
foreach($p in $paths){ ^
    $exists=$false; ^
    foreach($c in $current){ ^
        if($c.Trim().ToLower() -eq $p.Trim().ToLower()){ ^
            $exists=$true; ^
        } ^
    }; ^
    if(-not $exists){ ^
        if($envPath -eq ''){ ^
            $envPath=$p ^
        } else { ^
            $envPath+=';'+$p ^
        } ^
    } ^
}; ^
[Environment]::SetEnvironmentVariable('Path',$envPath,'User')"

echo User PATH updated.

:: ================================
:: REFRESH ENVIRONMENT VARIABLES
:: ================================

echo Refreshing system environment variables...
RUNDLL32.EXE USER32.DLL,SendMessageTimeout 0xffff 0x1A 0 "Environment" 2 5000

echo Environment variables refreshed successfully.

echo =============================================
echo All tasks completed.
echo =============================================
echo IMPORTANT: Please restart system for PATH to apply everywhere.
echo =============================================
echo Launching Restart Prompt...
echo =============================================

:: Wait for permission exe to finish (optional)
timeout /t 2 /nobreak >nul

:: Run restart confirmation EXE (wait until user clicks)
"%~dp0MessageBox.exe"

endlocal
exit


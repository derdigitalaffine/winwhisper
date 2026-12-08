!include "x64.nsh"
!include "WordFunc.nsh"

; The product's stable appId/GUID is shared by all official releases.
; Let electron-builder invoke the registered uninstaller with its upgrade/data
; preservation flags. Never recursively delete a guessed directory or another
; product, and never run an arbitrary command discovered by display name.
!macro WWReadPrevious ROOT LOCATION VERSIONVAR COMMANDVAR
  ReadRegStr ${LOCATION} ${ROOT} "${INSTALL_REGISTRY_KEY}" InstallLocation
  ReadRegStr ${VERSIONVAR} ${ROOT} "${UNINSTALL_REGISTRY_KEY}" DisplayVersion
  ReadRegStr ${COMMANDVAR} ${ROOT} "${UNINSTALL_REGISTRY_KEY}" UninstallString
!macroend

!macro customInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "WinWhisper Studio benötigt Windows x64." /SD IDOK
    SetErrorLevel 2
    Quit
  ${EndIf}
  Push $R0
  Push $R1
  Push $R2
  Push $R3
  Push $R4
  Push $R5
  Push $R6
  Push $R7
  StrCpy $R7 "CurrentUser"
  !insertmacro WWReadPrevious HKCU $R0 $R1 $R2
  !insertmacro WWReadPrevious HKLM $R3 $R4 $R5

  ; Two scopes require an explicit operator decision, rather than silently
  ; removing an all-users installation or leaving two copies behind.
  ${If} $R0 != ""
  ${OrIf} $R1 != ""
  ${OrIf} $R2 != ""
    ${If} $R3 != ""
    ${OrIf} $R4 != ""
    ${OrIf} $R5 != ""
      MessageBox MB_ICONSTOP "WinWhisper ist sowohl für diesen Benutzer als auch für alle Benutzer registriert. Bitte zuerst die nicht benötigte Installation unter Windows-Einstellungen > Apps deinstallieren. Deine Projektdaten bleiben erhalten." /SD IDOK
      SetErrorLevel 2
      Quit
    ${EndIf}
  ${Else}
    StrCpy $R0 $R3
    StrCpy $R1 $R4
    StrCpy $R2 $R5
    StrCpy $R7 "all"
  ${EndIf}

  ${If} $R0 != ""
  ${OrIf} $R1 != ""
  ${OrIf} $R2 != ""
    ; A scope change can otherwise leave a second installation behind.
    ${If} $installMode != $R7
      MessageBox MB_ICONSTOP "WinWhisper ist bereits in einem anderen Installationsbereich vorhanden. Bitte die bisherige Installationsart beibehalten oder die bisherige Version zuerst deinstallieren." /SD IDOK
      SetErrorLevel 2
      Quit
    ${EndIf}
    ; Older NSIS releases may have saved a quoted /D path.
    ${WordReplace} $R0 '"' "" "+" $R0
    ${If} $R0 == ""
    ${OrIf} $R2 == ""
      MessageBox MB_ICONSTOP "Eine frühere WinWhisper-Installation ist unvollständig registriert. Bitte repariere oder deinstalliere sie zuerst über die Windows-Einstellungen. Es wurden keine Dateien gelöscht." /SD IDOK
      SetErrorLevel 2
      Quit
    ${EndIf}
    IfFileExists "$R0\${UNINSTALL_FILENAME}" ww_old_uninstaller_exists
      MessageBox MB_ICONSTOP "Die frühere WinWhisper-Installation wurde erkannt, aber ihr Deinstallationsprogramm fehlt.$\r$\n$R0$\r$\nBitte repariere die Altinstallation. Die neue Installation wird nicht über defekte Programmdateien geschrieben." /SD IDOK
      SetErrorLevel 2
      Quit
    ww_old_uninstaller_exists:
    ; The stock NSIS update engine owns the actual uninstall/upgrade. Check
    ; the version here before touching either the old install or user data.
    ${If} $R1 != ""
      ${VersionCompare} "$R1" "${VERSION}" $R6
      ${If} $R6 == 1
        MessageBox MB_ICONSTOP "Eine neuere Version ($R1) ist bereits installiert. Dieses Setup (${VERSION}) würde sie durch eine ältere Version ersetzen. Installation abgebrochen." /SD IDOK
        SetErrorLevel 2
        Quit
      ${EndIf}
    ${Else}
      StrCpy $R1 "unbekannt"
    ${EndIf}
    MessageBox MB_YESNO|MB_ICONQUESTION "WinWhisper $R1 wurde erkannt.$\r$\n$\r$\nInstallationsordner: $R0$\r$\n$\r$\nDas Setup ersetzt die bisherige Programmversion durch ${VERSION}. Aufnahmen, Projekte, Einstellungen und Modelle im Benutzerordner bleiben erhalten.$\r$\n$\r$\nBitte laufende Aufnahmen vorher beenden. Fortfahren?" /SD IDYES IDYES ww_upgrade_confirmed
      SetErrorLevel 1
      Quit
    ww_upgrade_confirmed:
  ${EndIf}

  Pop $R7
  Pop $R6
  Pop $R5
  Pop $R4
  Pop $R3
  Pop $R2
  Pop $R1
  Pop $R0
  ClearErrors
!macroend

; Existing registrations fix the installation scope on the assisted page.
; New installations retain the normal choice. The uninstaller is unaffected.
!macro customInstallMode
  !ifndef BUILD_UNINSTALLER
    Push $R0
    ReadRegStr $R0 HKCU "${INSTALL_REGISTRY_KEY}" InstallLocation
    ${If} $R0 != ""
      StrCpy $isForceCurrentInstall "1"
    ${Else}
      ReadRegStr $R0 HKLM "${INSTALL_REGISTRY_KEY}" InstallLocation
      ${If} $R0 != ""
        StrCpy $isForceMachineInstall "1"
      ${EndIf}
    ${EndIf}
    Pop $R0
    ClearErrors
  !endif
!macroend

!macro customUnInstall
  ; Keep userData on both upgrades and manual uninstall.
!macroend

' ============================================================
' AutoLoc - Lanceur Windows
' Double-cliquer sur ce fichier pour demarrer l'application.
' ============================================================
Option Explicit

Dim shell, fso, dossier, py, ret, rep
Set shell = CreateObject("WScript.Shell")
Set fso   = CreateObject("Scripting.FileSystemObject")

dossier = fso.GetParentFolderName(WScript.ScriptFullName)

' ------------------------------------------------------------
' Fonction : le serveur repond-il sur /api/ping ?
' ------------------------------------------------------------
Function ServeurActif()
    Dim http
    ServeurActif = False
    On Error Resume Next
    Set http = CreateObject("MSXML2.XMLHTTP")
    http.Open "GET", "http://localhost:5000/api/ping", False
    http.Send
    If Err.Number = 0 Then
        If http.Status = 200 Then ServeurActif = True
    End If
    Err.Clear
    On Error GoTo 0
End Function

' ------------------------------------------------------------
' Fonction : execute une commande cachee et renvoie son code
' ------------------------------------------------------------
Function Executer(cmd)
    On Error Resume Next
    Executer = shell.Run("cmd /c " & cmd, 0, True)
    If Err.Number <> 0 Then Executer = -1
    Err.Clear
    On Error GoTo 0
End Function

' ============================================================
' 0. AVERTISSEMENT SI LE DOSSIER EST SUR ONEDRIVE / DROPBOX
' ============================================================
Dim dossierUpper
dossierUpper = UCase(dossier)
If InStr(dossierUpper, "ONEDRIVE") > 0 Or InStr(dossierUpper, "DROPBOX") > 0 Or InStr(dossierUpper, "GOOGLE DRIVE") > 0 Then
    rep = MsgBox("ATTENTION : AutoLoc est dans un dossier synchronise cloud :" & vbCrLf & dossier & vbCrLf & vbCrLf & _
                 "Cela peut corrompre la base de donnees." & vbCrLf & _
                 "Deplacez le dossier AutoLoc vers C:\AutoLoc\ ou le Bureau." & vbCrLf & vbCrLf & _
                 "Continuer quand meme ?", _
                 vbExclamation + vbYesNo, "AutoLoc - Avertissement important")
    If rep = vbNo Then WScript.Quit
End If

' ============================================================
' 1. CREER LES DOSSIERS NECESSAIRES
' ============================================================
If Not fso.FolderExists(dossier & "\backups") Then fso.CreateFolder(dossier & "\backups")
If Not fso.FolderExists(dossier & "\libs")    Then fso.CreateFolder(dossier & "\libs")

' ============================================================
' 2. SI LE SERVEUR TOURNE DEJA : OUVRIR LE NAVIGATEUR ET QUITTER
' ============================================================
If ServeurActif() Then
    shell.Run "http://localhost:5000"
    WScript.Quit
End If

' ============================================================
' 3. TROUVER PYTHON ("python" ou le lanceur "py")
' ============================================================
py = ""
If Executer("python --version") = 0 Then
    py = "python"
ElseIf Executer("py -3 --version") = 0 Then
    py = "py -3"
End If

If py = "" Then
    MsgBox "Python n'est pas installe sur ce PC." & vbCrLf & vbCrLf & _
           "Installez Python 3 depuis python.org" & vbCrLf & _
           "et cochez 'Add Python to PATH' pendant l'installation.", _
           vbCritical, "AutoLoc - Erreur"
    WScript.Quit
End If

' ============================================================
' 4. VERIFIER / INSTALLER LES DEPENDANCES (flask, flask-cors, waitress)
' ============================================================
If Executer(py & " -c ""import flask, flask_cors, waitress""") <> 0 Then
    Executer py & " -m pip install --quiet flask flask-cors waitress"
    If Executer(py & " -c ""import flask, flask_cors""") <> 0 Then
        MsgBox "Impossible d'installer les dependances automatiquement." & vbCrLf & vbCrLf & _
               "Verifiez votre connexion Internet, puis ouvrez une invite de commande et tapez :" & vbCrLf & _
               "  " & py & " -m pip install flask flask-cors waitress", _
               vbCritical, "AutoLoc - Erreur"
        WScript.Quit
    End If
End If

' ============================================================
' 5. LANCER LE SERVEUR (fenetre cachee)
' ============================================================
shell.Run "cmd /c cd /d """ & dossier & """ && " & py & " app.py", 0, False

' ============================================================
' 6. ATTENDRE QUE LE SERVEUR SOIT PRET (max 30 secondes)
' ============================================================
Dim tentative, pret
pret = False
For tentative = 1 To 30
    WScript.Sleep 1000
    If ServeurActif() Then
        pret = True
        Exit For
    End If
Next

' ============================================================
' 7. OUVRIR LE NAVIGATEUR
' ============================================================
If pret Then
    shell.Run "http://localhost:5000"
Else
    MsgBox "Le serveur AutoLoc n'a pas pu demarrer." & vbCrLf & vbCrLf & _
           "Ouvrez le fichier autoloc.log dans le dossier :" & vbCrLf & dossier, _
           vbExclamation, "AutoLoc - Avertissement"
    WScript.Quit
End If

' ============================================================
' 8. RACCOURCI DANS LE DEMARRAGE DE WINDOWS (une seule fois)
' ============================================================
Dim lnkPath, oShortcut
lnkPath = shell.SpecialFolders("Startup") & "\AutoLoc.lnk"
If Not fso.FileExists(lnkPath) Then
    Set oShortcut = shell.CreateShortcut(lnkPath)
    oShortcut.TargetPath = WScript.ScriptFullName
    oShortcut.WorkingDirectory = dossier
    oShortcut.Description = "AutoLoc - Gestion de location"
    oShortcut.Save
End If

' ============================================================
' 9. SURVEILLANCE : relance le serveur s'il s'arrete
'    Le script est reecrit a chaque lancement (jamais une ancienne version)
'    et un seul exemplaire tourne a la fois.
' ============================================================
Dim watchdogScript, ts
watchdogScript = dossier & "\watchdog_autoloc.vbs"

Set ts = fso.CreateTextFile(watchdogScript, True)
ts.WriteLine "Option Explicit"
ts.WriteLine "Dim shell, fso, dossier, http, ok"
ts.WriteLine "Set shell = CreateObject(""WScript.Shell"")"
ts.WriteLine "Set fso = CreateObject(""Scripting.FileSystemObject"")"
ts.WriteLine "dossier = fso.GetParentFolderName(WScript.ScriptFullName)"
ts.WriteLine "Do"
ts.WriteLine "  WScript.Sleep 30000"
ts.WriteLine "  ok = False"
ts.WriteLine "  On Error Resume Next"
ts.WriteLine "  Set http = CreateObject(""MSXML2.XMLHTTP"")"
ts.WriteLine "  http.Open ""GET"", ""http://localhost:5000/api/ping"", False"
ts.WriteLine "  http.Send"
ts.WriteLine "  If Err.Number = 0 Then"
ts.WriteLine "    If http.Status = 200 Then ok = True"
ts.WriteLine "  End If"
ts.WriteLine "  Err.Clear"
ts.WriteLine "  On Error GoTo 0"
ts.WriteLine "  If Not ok Then"
ts.WriteLine "    shell.Run ""cmd /c cd /d """""" & dossier & """""" && " & Replace(py, """", """""") & " app.py"", 0, False"
ts.WriteLine "    WScript.Sleep 8000"
ts.WriteLine "  End If"
ts.WriteLine "Loop"
ts.Close

' Lancer la surveillance seulement si elle ne tourne pas deja
Dim wmi, procs
On Error Resume Next
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
Set procs = wmi.ExecQuery("SELECT ProcessId FROM Win32_Process WHERE Name = 'wscript.exe' AND CommandLine LIKE '%watchdog_autoloc.vbs%'")
If Err.Number <> 0 Then
    Err.Clear
    shell.Run "wscript.exe """ & watchdogScript & """", 0, False
ElseIf procs.Count = 0 Then
    shell.Run "wscript.exe """ & watchdogScript & """", 0, False
End If
On Error GoTo 0

# Multi Frost Server(と単独キット)— SD カード(SSD)準備ツール(Windows)
# Raspberry Pi Imager で書き込んだ直後の bootfs にある user-data へ、自動セットアップを追記する。
# Imager で設定したユーザー名・Wi-Fi・SSH などはそのまま残る。
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$ErrorActionPreference = 'Stop'
$Tag = 'v0.9.101'
# キットの種類(リリースのときに、キットごとの zip で書き換える)
$Edition = 'multi'
$KitName = 'Multi Frost Server'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

function Read-Snip([string]$name) {
  ([IO.File]::ReadAllText((Join-Path $here $name))).Trim() -replace '__TAG__', $Tag -replace '__ED__', $Edition
}

function Add-Items([string]$text, [string]$key, [string[]]$items) {
  $lines = New-Object System.Collections.Generic.List[string]
  $lines.AddRange([string[]]($text -split "`n"))
  $idx = -1
  for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match ('^' + $key + '\s*:\s*$')) { $idx = $i; break }
  }
  if ($idx -ge 0) {
    $indent = '  '
    for ($j = $idx + 1; $j -lt $lines.Count; $j++) {
      if ($lines[$j].Trim() -eq '') { continue }
      if ($lines[$j] -match '^(\s*)-') { $indent = $Matches[1] }
      break
    }
    $k = $idx + 1
    foreach ($it in $items) { $lines.Insert($k, $indent + $it); $k++ }
    return ($lines -join "`n")
  }
  $t = $text.TrimEnd("`n") + "`n" + $key + ":`n"
  foreach ($it in $items) { $t += '  ' + $it + "`n" }
  return $t
}

# ---- ホスト名の長さの確認
# 15 文字を超えると、NAS(openmediavault)で Windows のファイル共有(SMB/CIFS)を有効にできない
$HostMax = 15
function Get-ShortName([string]$name) {
  $s = $name.ToLower()
  while ($s.Length -gt $HostMax -and $s.Contains('-')) { $s = $s.Substring(0, $s.LastIndexOf('-')) }
  if ($s.Length -gt $HostMax) { $s = $s.Substring(0, $HostMax) }
  $s = $s.Trim('-')
  if ($s -eq '') { $s = 'multi-frost' }
  return $s
}
function Test-HostName([string]$name) {
  return ($name.Length -le $HostMax) -and ($name -cmatch '^[a-z0-9]([a-z0-9-]*[a-z0-9])?$') -and ($name -notmatch '^[0-9]+$')
}
# user-data の hostname: と fqdn: の行で、値が旧名のものだけ書き換える
function Rename-InUserData([string]$text, [string]$old, [string]$new) {
  $lines = $text -split "`n"
  for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match '^(hostname|fqdn)(\s*:\s*)(["'']?)([^"''\s#]+)(.*)$') {
      $key = $Matches[1]; $sep = $Matches[2]; $q = $Matches[3]; $val = $Matches[4]; $rest = $Matches[5]
      if ($val -eq $old) { $val = $new }
      elseif ($key -eq 'fqdn' -and $val.StartsWith($old + '.')) { $val = $new + $val.Substring($old.Length) }
      if ($q -ne '' -and $rest.StartsWith($q)) { $rest = $rest.Substring(1) }
      $lines[$i] = $key + $sep + $q + $val + $q + $rest
    }
  }
  return ($lines -join "`n")
}
# 長ければ短い名前を聞く。戻り値: 書き換えた user-data(中止なら $null)
function Confirm-HostName([string]$text) {
  if (-not ($text -match '(?m)^hostname:\s*["'']?([^"''\s#]+)')) { return $text }
  $hn = $Matches[1]
  if ($hn.Length -le $HostMax) { return $text }
  Add-Type -AssemblyName Microsoft.VisualBasic
  $msg = "ホスト名「$hn」は $($hn.Length) 文字です。`n$HostMax 文字を超えると、NAS(openmediavault)で Windows のファイル共有(SMB/CIFS)を有効にできません。`n管理画面のアドレス(http://ホスト名.local/)も、この名前になります。`n`n$HostMax 文字以内の名前を入力してください(半角の英小文字・数字・ハイフン)。`n「-」だけを入力すると、今の名前のまま続けます。"
  $def = Get-ShortName $hn
  while ($true) {
    $ans = [Microsoft.VisualBasic.Interaction]::InputBox($msg, ($KitName + ' — ホスト名'), $def)
    if ($ans -eq '') { return $null }          # キャンセル
    $ans = $ans.Trim().ToLower()
    if ($ans -eq '-') { return $text }
    if (Test-HostName $ans) { return (Rename-InUserData $text $hn $ans) }
    [Windows.Forms.MessageBox]::Show("使えるのは $HostMax 文字以内の半角の英小文字・数字・ハイフン(先頭と末尾以外)です。", $KitName, 'OK', 'Warning') | Out-Null
    $def = $ans
  }
}

function Find-Boot {
  Get-PSDrive -PSProvider FileSystem | Where-Object {
    (Test-Path (Join-Path $_.Root 'cmdline.txt')) -and (Test-Path (Join-Path $_.Root 'config.txt'))
  }
}

# ---- 画面
$form = New-Object Windows.Forms.Form
$form.Text = "$KitName — SD カード準備 ($Tag)"
$form.Size = New-Object Drawing.Size(560, 360)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$font = New-Object Drawing.Font('Yu Gothic UI', 10)
$form.Font = $font

$lbl = New-Object Windows.Forms.Label
$lbl.Text = "Raspberry Pi Imager で書き込んだ SD カード(または SSD)を選んでください。`n初回起動時に $KitName が自動で導入されます。"
$lbl.Location = New-Object Drawing.Point(16, 14); $lbl.Size = New-Object Drawing.Size(520, 44)
$form.Controls.Add($lbl)

$combo = New-Object Windows.Forms.ComboBox
$combo.DropDownStyle = 'DropDownList'
$combo.Location = New-Object Drawing.Point(16, 64); $combo.Size = New-Object Drawing.Size(400, 28)
$form.Controls.Add($combo)

$reload = New-Object Windows.Forms.Button
$reload.Text = '再検索'; $reload.Location = New-Object Drawing.Point(426, 62); $reload.Size = New-Object Drawing.Size(100, 30)
$form.Controls.Add($reload)

$chk = New-Object Windows.Forms.CheckBox
$chk.Text = 'Wi-Fi 部品の認証タイムアウト対策を入れる(通常は不要)'
$chk.Checked = $false
$chk.Location = New-Object Drawing.Point(16, 108); $chk.Size = New-Object Drawing.Size(500, 26)
$form.Controls.Add($chk)

$note = New-Object Windows.Forms.Label
$note.Text = "Pi とルーターの組み合わせによっては、逆につながらなくなります。`n入れずにつながらなかった場合だけ試してください(WPA3 だけのルーターでは使えません)。`n省電力の無効化と、切断時の自動復旧は、この設定に関係なく入ります。"
$note.ForeColor = [Drawing.Color]::DimGray
$note.Location = New-Object Drawing.Point(34, 136); $note.Size = New-Object Drawing.Size(500, 70)
$form.Controls.Add($note)

$go = New-Object Windows.Forms.Button
$go.Text = '書き込む'
$go.Location = New-Object Drawing.Point(316, 260); $go.Size = New-Object Drawing.Size(100, 36)
$form.Controls.Add($go)
$cancel = New-Object Windows.Forms.Button
$cancel.Text = '閉じる'
$cancel.Location = New-Object Drawing.Point(426, 260); $cancel.Size = New-Object Drawing.Size(100, 36)
$cancel.Add_Click({ $form.Close() })
$form.Controls.Add($cancel)

function Fill {
  $combo.Items.Clear()
  foreach ($d in Find-Boot) { [void]$combo.Items.Add($d.Root) }
  if ($combo.Items.Count -gt 0) { $combo.SelectedIndex = 0; $go.Enabled = $true }
  else { [void]$combo.Items.Add('(見つかりません。SD カードを挿し直して「再検索」)'); $combo.SelectedIndex = 0; $go.Enabled = $false }
}
$reload.Add_Click({ Fill })

$go.Add_Click({
  try {
    $root = [string]$combo.SelectedItem
    $ud = Join-Path $root 'user-data'
    if (-not (Test-Path $ud)) {
      [Windows.Forms.MessageBox]::Show("user-data が見つかりません。`nRaspberry Pi Imager で「OS のカスタマイズ」(ユーザー名・Wi-Fi など)を設定して書き込み直してください。", $KitName, 'OK', 'Warning') | Out-Null
      return
    }
    $text = [IO.File]::ReadAllText($ud) -replace "`r`n", "`n"
    if ($text -match 'mfs-install\.sh') {
      [Windows.Forms.MessageBox]::Show("この SD カードには設定済みです。`n設定を変える場合は、Imager で書き込み直してから実行してください。", $KitName, 'OK', 'Information') | Out-Null
      return
    }
    # ホスト名の長さは NAS(Windows のファイル共有)のためなので、Multi のときだけ確かめる
    if ($Edition -eq 'multi') {
      $text = Confirm-HostName $text
      if ($null -eq $text) { return }
    }
    $text = Add-Items $text 'bootcmd' @(Read-Snip 'snippet-bootcmd-powersave.txt')
    # Wi-Fi 部品の対策は cmdline.txt に書く(最初の起動からドライバがこの設定で読み込まれる)
    if ($chk.Checked) {
      $cl = Join-Path $root 'cmdline.txt'
      $c = ([IO.File]::ReadAllText($cl)).Trim()
      if ($c -notmatch 'brcmfmac\.feature_disable=') {
        [IO.File]::WriteAllText($cl, $c + ' brcmfmac.feature_disable=0x82000' + "`n", (New-Object System.Text.UTF8Encoding($false)))
      }
    }
    $text = Add-Items $text 'runcmd' @(Read-Snip 'snippet-runcmd.txt')
    [IO.File]::WriteAllText($ud, $text, (New-Object System.Text.UTF8Encoding($false)))
    [Windows.Forms.MessageBox]::Show("書き込みました。`nSD カードを安全に取り外して Pi に挿し、電源を入れてください。`n`n10〜20 分ほどで http://<Pi の名前>.local/ に管理画面が出ます。", $KitName, 'OK', 'Information') | Out-Null
    $form.Close()
  } catch {
    [Windows.Forms.MessageBox]::Show("失敗しました: $($_.Exception.Message)", $KitName, 'OK', 'Error') | Out-Null
  }
})

Fill
[void]$form.ShowDialog()

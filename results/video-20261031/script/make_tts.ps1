Add-Type -AssemblyName System.Speech
$root = 'D:/桌面/高校迎新/results/video-20261031'
$scenes = Get-Content "$root/script/scenes.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SelectVoice('Microsoft Huihui Desktop')
$synth.Rate = -2
$synth.Volume = 100
foreach ($s in $scenes) {
  $path = "$root/audio/$($s.id).wav"
  $synth.SetOutputToWaveFile($path)
  $synth.Speak($s.narration)
  $synth.SetOutputToNull()
  Write-Output "$($s.id) -> $path"
}
$synth.Dispose()

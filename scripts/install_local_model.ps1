$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
New-Item -ItemType Directory -Path .local-model -Force | Out-Null
$target = '.local-model/qwen.gguf'
$hash = '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db'
if (!(Test-Path $target) -or (Get-FileHash $target).Hash -ne $hash) {
    curl.exe -fL --retry 3 'https://modelscope.cn/models/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/master/qwen2.5-0.5b-instruct-q4_k_m.gguf' -o "$target.part"
    if ($LASTEXITCODE -ne 0 -or (Get-FileHash "$target.part").Hash -ne $hash) { throw "Model download or verification failed" }
    Move-Item -LiteralPath "$target.part" -Destination $target -Force
}
npm.cmd install --prefix .local-model --no-audit --no-fund --ignore-scripts --omit=optional node-llama-cpp@3.22.5 '@node-llama-cpp/win-x64@3.22.5'
if ($LASTEXITCODE -ne 0) { throw "Model runtime install failed" }
'{"prompt":"Choose A","options":["A","B"]}' | node scripts/explain.mjs
if ($LASTEXITCODE -ne 0) { throw "Model check failed" }

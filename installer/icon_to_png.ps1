param(
    [Parameter(Mandatory=$true)][string]$Source,
    [Parameter(Mandatory=$true)][string]$OutputDirectory
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
[System.IO.Directory]::CreateDirectory($OutputDirectory) | Out-Null

function Write-IconBitmap($bitmap, [int]$size, [string]$path) {
    $stride = 4 * [int][Math]::Ceiling($size / 32)
    $mask = [byte[]]::new($stride * $size)
    $writer = [IO.BinaryWriter]::new([IO.File]::Create($path))
    try {
        $writer.Write([int]40)
        $writer.Write($size)
        $writer.Write([int]($size * 2))
        $writer.Write([uint16]1)
        $writer.Write([uint16]32)
        $writer.Write([byte[]]::new(24))
        for ($y = $size - 1; $y -ge 0; $y--) {
            for ($x = 0; $x -lt $size; $x++) {
                $pixel = $bitmap.GetPixel($x, $y)
                $writer.Write($pixel.B)
                $writer.Write($pixel.G)
                $writer.Write($pixel.R)
                $writer.Write($pixel.A)
                if ($pixel.A -eq 0) {
                    $index = ($size - 1 - $y) * $stride + [int][Math]::Floor($x / 8)
                    $mask[$index] = $mask[$index] -bor (128 -shr ($x % 8))
                }
            }
        }
        $writer.Write($mask)
    } finally { $writer.Dispose() }
}

$image = [System.Drawing.Image]::FromFile($Source)
try {
    foreach ($size in @(16,20,24,32,40,48,64,128,256)) {
        $bitmap = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
        try {
            $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
            try {
                $graphics.Clear([System.Drawing.Color]::Transparent)
                $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
                $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
                $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
                $graphics.DrawImage($image, [System.Drawing.Rectangle]::new(0,0,$size,$size))
            } finally { $graphics.Dispose() }
            if ($size -eq 256) {
                $bitmap.Save((Join-Path $OutputDirectory '256.png'), [System.Drawing.Imaging.ImageFormat]::Png)
            } else {
                Write-IconBitmap $bitmap $size (Join-Path $OutputDirectory "$size.dib")
            }
        } finally { $bitmap.Dispose() }
    }
} finally { $image.Dispose() }

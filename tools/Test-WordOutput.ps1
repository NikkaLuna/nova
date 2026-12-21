[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$ResumePath,
    [Parameter(Mandatory)][string]$CoverLetterPath
)

# Mechanical gate for an evidence-rich review pair. Content and template still need visual review.
$ErrorActionPreference = 'Stop'
$Measure = Join-Path $PSScriptRoot 'Measure-WordDocument.ps1'
$Resume = & $Measure -Path (Resolve-Path -LiteralPath $ResumePath).Path | ConvertFrom-Json
$Letter = & $Measure -Path (Resolve-Path -LiteralPath $CoverLetterPath).Path | ConvertFrom-Json

if ($Resume.pages -ne 2 -or $Letter.pages -ne 1) {
    throw "Word measured $($Resume.pages) resume pages and $($Letter.pages) letter pages. Expected two and one."
}
if ($null -eq $Resume.first_text_bottom -or $null -eq $Resume.last_text_bottom -or $null -eq $Letter.last_text_bottom) {
    throw 'Word could not measure the visible text on every page. Document validation is incomplete.'
}

function Test-Gap([string]$Page, [double]$Gap, [double]$Minimum, [double]$Maximum) {
    # A one-point tolerance accounts for Word layout coordinates rounding to whole points.
    if ($Gap -lt ($Minimum - 1) -or $Gap -gt ($Maximum + 1)) {
        throw "$Page has $([math]::Round($Gap, 1)) pt of bottom whitespace. Expected $Minimum to $Maximum pt for this review."
    }
    return [math]::Round($Gap, 1)
}

[ordered]@{
    resume_pages = $Resume.pages
    resume_page_one_bottom_pt = Test-Gap 'Resume page one' ($Resume.page_height - $Resume.first_text_bottom) 36 72
    resume_page_two_bottom_pt = Test-Gap 'Resume page two' ($Resume.page_height - $Resume.last_text_bottom) 36 54
    letter_pages = $Letter.pages
    letter_bottom_pt = Test-Gap 'Cover letter' ($Letter.page_height - $Letter.last_text_bottom) 54 72
} | ConvertTo-Json

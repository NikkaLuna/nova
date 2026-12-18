[CmdletBinding()]
param([Parameter(Mandatory)][string]$Path)

# Opens a read-only copy in a separate, hidden Word instance, reports pagination as JSON and closes
# only that instance. Nova calls this for page checks; it never saves the document.
$ErrorActionPreference = 'Stop'
$Word = $null
$Document = $null
try {
    $Word = New-Object -ComObject Word.Application
    $Word.Visible = $false
    $Word.DisplayAlerts = 0
    $Document = $Word.Documents.Open($Path, $false, $true, $false)
    $Document.Repaginate()
    $Pages = @()
    foreach ($Paragraph in $Document.Paragraphs) {
        $Pages += [int]$Paragraph.Range.Information(3)
    }
    $Last = $Document.Paragraphs.Last.Range
    $Setup = $Document.PageSetup
    [ordered]@{
        pages = [int]$Document.ComputeStatistics(2)
        paragraph_pages = $Pages
        last_top = [double]$Last.Information(6)
        page_height = [double]$Setup.PageHeight
        top_margin = [double]$Setup.TopMargin
        bottom_margin = [double]$Setup.BottomMargin
    } | ConvertTo-Json -Compress
} finally {
    if ($Document) { $Document.Close([ref]0) | Out-Null }
    if ($Word) {
        # Quit only an instance holding no other documents, so a Word window the owner is using is never closed.
        if ($Word.Documents.Count -eq 0) { $Word.Quit([ref]0) | Out-Null }
        [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($Word)
    }
}

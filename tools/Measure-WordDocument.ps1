[CmdletBinding()]
param([Parameter(Mandatory)][string]$Path, [string]$PdfPath)

# Opens a read-only copy in a separate, hidden Word instance, reports pagination as JSON and closes
# only that instance. Nova calls this for page checks; it never saves the document.
$ErrorActionPreference = 'Stop'
$Word = $null
$Document = $null
function Get-BodyBottom($Layout, [double]$PageHeight) {
    $Bottom = $null
    $Scale = $PageHeight / [double]$Layout.Height
    foreach ($Rectangle in $Layout.Rectangles) {
        if ($Rectangle.RectangleType -ne 0 -or $Rectangle.Range.StoryType -ne 1) { continue }
        for ($Index = $Rectangle.Lines.Count; $Index -gt 0; $Index--) {
            $Line = $Rectangle.Lines.Item($Index)
            if ($Line.Range.Text.Trim([char[]](0..32))) {
                $Edge = ([double]$Line.Top + [double]$Line.Height) * $Scale
                if ($null -eq $Bottom -or $Edge -gt $Bottom) { $Bottom = $Edge }
                break
            }
        }
    }
    return $Bottom
}
try {
    $Word = New-Object -ComObject Word.Application
    $Word.Visible = $false
    $Word.DisplayAlerts = 0
    $Document = $Word.Documents.Open($Path, $false, $true, $false)
    $Document.Repaginate()
    $Count = [int]$Document.ComputeStatistics(2)
    $Pages = @()
    $EndPages = @()
    foreach ($Paragraph in $Document.Paragraphs) {
        $Range = $Paragraph.Range.Duplicate
        $Start = $Range.Start
        $End = [Math]::Max($Start, $Range.End - 2) # last text position, before the paragraph mark
        $Range.SetRange($Start, $Start)
        $Pages += [int]$Range.Information(3)
        $Range.SetRange($End, $End)
        $EndPages += [int]$Range.Information(3)
    }
    $Setup = $Document.PageSetup
    $Bottom = $null
    $FirstBottom = $null
    try {
        $Layout = $Document.ActiveWindow.ActivePane.Pages
        $Bottom = Get-BodyBottom ($Layout.Item($Count)) $Setup.PageHeight
        if ($Count -eq 2) { $FirstBottom = Get-BodyBottom ($Layout.Item(1)) $Setup.PageHeight }
    } catch {
        # Word can still verify page count if print-layout geometry is unavailable.
        $Bottom = $null
    }
    if ($PdfPath) { $Document.ExportAsFixedFormat($PdfPath, 17) }
    [ordered]@{
        pages = $Count
        paragraph_pages = $Pages
        paragraph_end_pages = $EndPages
        last_text_bottom = $Bottom
        first_text_bottom = $FirstBottom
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

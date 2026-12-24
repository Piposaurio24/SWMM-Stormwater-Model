# Copies cuhp/subcatchments.csv and cuhp/rainfall.csv into a new copy of the CUHP workbook (step 7).
#
#     powershell -ExecutionPolicy Bypass -File cuhp\fill_workbook.ps1
#
# Needs Windows and desktop Excel. Macros stay switched off while it works, so nothing is calculated here:
# README.md in this folder says how to run CUHP itself.

$ErrorActionPreference = "Stop"
$template = Join-Path $PSScriptRoot "..\data\raw\cuhp_2.0.2.xltm"
$target = Join-Path $PSScriptRoot "west_highland_cuhp.xlsm"
$source = "https://www.mhfd.org/files/7aecfdfc3/MHFD+Colorado+Urban+Hydrograph+Procedure+Version+2.0.2.xltm"

if (Test-Path $target) { throw "$target already exists. Move or delete it first, so that no work in it is lost." }
if (-not (Test-Path $template)) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest $source -OutFile $template -UseBasicParsing
}
$template = (Resolve-Path $template).Path
$subs = @(Import-Csv (Join-Path $PSScriptRoot "subcatchments.csv"))
$rain = @(Import-Csv (Join-Path $PSScriptRoot "rainfall.csv"))
$us = [Globalization.CultureInfo]::InvariantCulture
function ConvertTo-Number($text) { [double]::Parse($text, $us) }

$excel = New-Object -ComObject Excel.Application
try {
    $excel.AutomationSecurity = 3   # macros off
    $excel.DisplayAlerts = $false
    $book = $excel.Workbooks.Add($template)

    $intro = $book.Worksheets.Item("Intro")
    $intro.Range("E31").Value2 = "West Highland, Denver"
    $intro.Range("E32").Value2 = "81 sub-catchments; inputs written by src/cuhp_inputs.py"
    $intro.Range("E33").Value2 = 1   # minutes; the manual asks for 1 below 90 acres
    $intro.Shapes.Item("ChkRelPath").ControlFormat.Value = 1   # results go next to the workbook
    $intro.Range("E35").Value2 = ".\west_highland.xlsx"
    $intro.Range("E36").Value2 = ".\west_highland.txt"

    $sheet = $book.Worksheets.Item("Subcatchments")
    $runs = $book.Worksheets.Item("Multiple Runs")
    $columns = "area_mi2", "centroid_length_mi", "length_mi", "slope", "impervious_pct", "pervious_storage_in",
        "impervious_storage_in", "initial_in_hr", "decay_per_s", "final_in_hr", "dcia_level"
    $n = $subs.Count
    $names = New-Object 'object[,]' $n, 1
    $gages = New-Object 'object[,]' $n, 1
    $values = New-Object 'object[,]' $n, $columns.Count
    $cover = New-Object 'object[,]' $n, 2
    for ($i = 0; $i -lt $n; $i++) {
        $names[$i, 0] = $subs[$i].subcatchment
        $gages[$i, 0] = $subs[$i].raingage
        for ($c = 0; $c -lt $columns.Count; $c++) { $values[$i, $c] = ConvertTo-Number $subs[$i].($columns[$c]) }
        $cover[$i, 0] = $cover[$i, 1] = ConvertTo-Number $subs[$i].impervious_pct   # existing and future land use
    }
    $last = 10 + $n
    $sheet.Range("A11:A$last").Value2 = $names
    $sheet.Range("C11:C$last").Value2 = $gages
    $sheet.Range("D11:N$last").Value2 = $values
    $runs.Range("A11:A$last").Value2 = $names
    $runs.Range("B11:C$last").Value2 = $cover

    # Rainfall table: the water quality event first, then one row per return period
    $runs.Range("E11").Value2 = $subs[0].raingage
    $runs.Range("F11").Value2 = "WQ"
    $runs.Range("G11").Value2 = 0.6
    $runs.Range("H11").Value2 = "N/A"
    $depths = New-Object 'object[,]' $rain.Count, 3
    for ($i = 0; $i -lt $rain.Count; $i++) {
        $depths[$i, 0] = ConvertTo-Number $rain[$i].return_period_yr
        $depths[$i, 1] = ConvertTo-Number $rain[$i].one_hour_in
        $depths[$i, 2] = ConvertTo-Number $rain[$i].six_hour_in
    }
    $runs.Range("F12:H$(11 + $rain.Count)").Value2 = $depths

    # Scenario table: run it, number, existing land use, storm, no area correction
    $storms = @($rain | Where-Object { $_.run -eq "1" })
    $scenarios = New-Object 'object[,]' $storms.Count, 5
    for ($i = 0; $i -lt $storms.Count; $i++) {
        $scenarios[$i, 0] = "X"
        $scenarios[$i, 1] = [double]($i + 1)
        $scenarios[$i, 2] = "E"
        $scenarios[$i, 3] = ConvertTo-Number $storms[$i].return_period_yr
        $scenarios[$i, 4] = [double]0
    }
    $runs.Range("J11:N$(10 + $storms.Count)").Value2 = $scenarios
    $intro.Activate()
    $book.SaveAs($target, 52)   # 52 = workbook with macros
    $relative = $intro.Shapes.Item("ChkRelPath").ControlFormat.Value
    $book.Close($false)
    "Wrote $target : $($subs.Count) sub-catchments, $($storms.Count) storms. Relative paths box: $relative (1 = ticked)"
}
finally {
    $excel.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
}

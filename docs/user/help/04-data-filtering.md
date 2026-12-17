# 4. Data Filtering

## 4.1 Filter Panel

![Filter panel in Split View](assets/01-main-window@2x.png)
*The Filter panel (middle) next to the Datasets tree, with the Statistical tab open.*

The **Filter** panel (Ctrl+2) filters the current sheet — the line
**Applies to: dataset › sheet** at the top shows which one. It has two tabs,
and **Apply Filter** in a tab uses that tab's settings only:

### 1. Gene List Filtering

- Enter gene IDs or symbols in the text area (one per line)

- Paste from clipboard using **Ctrl+V**

- Load from file with **📁 Load…** under the list (or **File →Open Gene List**);
 **💾 Save…** writes the list to a file and **🗑️ Clear** empties it

- Click **Apply Filter** (under the list) to filter the active sheet

### 2. Statistical Filtering

- Set thresholds (one per line):

 - **padj ≤** Maximum adjusted p-value

 - **|log₂FC| ≥** Minimum absolute fold change

- **Direction:** up-regulated, down-regulated, or both

- Click **Apply Filter** (right under the thresholds)

## 4.2 Active Tab Filtering

- Switch to any tab (Whole Dataset, Filtered, Comparison results)

- Apply filters - they will be applied to the current tab

- Results appear in a new tab: **"Filtered: [original tab name]"**

## 4.3 Filter Results

Filtered results appear in a new tab with a descriptive name showing:

- Source tab name

- Number of genes filtered

- Filter criteria applied

## 4.4 Column Subset Sheet

To keep only certain *columns* (rather than certain rows), use
 **Analysis → 🧾 Select Columns → Subset Sheet...**:

1. A checklist of all columns in the active dataset opens, pre-ticked to
 match whatever is currently visible (per the Column Display Level)

2. Type in the filter box to narrow the list, and use
 **Select all** / **Clear all** for the currently filtered items

3. Click **OK** — a new child sheet is created with only the ticked
 columns; the original dataset is unchanged

Useful for trimming a wide table down to just the columns you want to export
 or paste into a report.

---
**See also**: [User Guide](https://github.com/ibs-CMG-NGS/cmg-seqviewer/blob/master/docs/user/user-guide.md) · [FAQ](24-faq.md)

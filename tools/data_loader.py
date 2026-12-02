from pathlib import Path
import sys
import pandas as pd
SUPPORTED_ENCODINGS = ["utf-8", "utf-8-sig", "gb18030", "gbk",]
# 支持的数据文件：逗号分隔的 .csv/.txt，以及可含多 sheet 的 .xlsx。
SUPPORTED_EXTENSIONS = {".csv", ".txt", ".xlsx"}
EXCEL_ENGINE = "openpyxl"


def _excel_available():
    """是否有 pandas.read_excel 所需的 openpyxl 引擎。"""
    try:
        import openpyxl  # noqa: F401
        return True
    except ImportError:
        return False


def _warn_excel_fallback():
    print(
        "[csv-analyzer] 未检测到 openpyxl，xlsx 使用内置解析器兜底；"
        "如需 pandas.read_excel 原生类型推断，请执行: pip install openpyxl",
        file=sys.stderr,
    )


def _list_xlsx_sheets_pandas(path):
    """用 pandas + openpyxl 列出 sheet 名，返回 [{"name","target"}]。"""
    with pd.ExcelFile(path, engine=EXCEL_ENGINE) as xls:
        return [{"name": name, "target": name} for name in xls.sheet_names]


def _clean_excel_columns(df):
    """统一 xlsx 的列名清洗：删除全空的未命名列，规范重名列。"""
    df = df.copy()
    headers = []
    for column in df.columns:
        name = str(column).strip()
        # pandas 对空表头会命名为 Unnamed: 0 / Unnamed: 0_level_0
        headers.append("" if name.startswith("Unnamed") else name)
    unnamed = get_unnamed_column_positions(headers)
    df = df.dropna(how="all")
    df, _ = remove_empty_columns(df, unnamed)
    df = clean_column_names(df, unnamed)
    return df

def validate_file(file_path):
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(
            f"File not found: {path}"
        )
    if not path.is_file():
        raise ValueError(
            f"Path is not a file: {path}"
        )
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Expected a .csv, comma-delimited .txt or .xlsx file, got: {path.suffix}"
        )
    return path

def read_raw_headers(file_path, encoding):
    try:
        header = pd.read_csv(file_path, encoding=encoding, header=None, nrows=1, dtype=str, keep_default_na=False)
        if header.empty:
            return []
        return header.iloc[0].tolist()
    except pd.errors.EmptyDataError:
        return []

def get_unnamed_column_positions(raw_headers):
    unnamed_positions = set()
    for index, header in enumerate(raw_headers):
        if header is None:
            unnamed_positions.add(index)
            continue
        header = str(header).strip()
        if not header:
            unnamed_positions.add(index)
    return unnamed_positions

def make_unique_columns(df):
    df = df.copy()
    seen = {}
    new_columns = []
    for column in df.columns:
        column = str(column).strip()
        if not column:
            column = "Unnamed"
        if column not in seen:
            seen[column] = 1
            new_columns.append(column)
        else:
            seen[column] += 1
            new_columns.append(
                f"{column}__{seen[column]}"
            )
    df.columns = new_columns
    return df

def remove_empty_columns(df, unnamed_positions=None):
    df = df.copy()
    if unnamed_positions is None:
        unnamed_positions = set()
    columns_to_remove = []
    for position in unnamed_positions:
        if position >= len(df.columns):
            continue
        column = df.columns[position]
        if df[column].isna().all():
            columns_to_remove.append(column)
    if columns_to_remove:
        df = df.drop(columns=columns_to_remove)
    return df, columns_to_remove

def clean_column_names(df, unnamed_positions=None):
    df = df.copy()
    unnamed_positions = (unnamed_positions or set())
    cleaned_columns = []
    for position, column in enumerate(df.columns):
        column = str(column).strip()
        # 原始表头为空。
        if position in unnamed_positions:
            if not column or column.startswith("Unnamed:"):
                column = "Unnamed"
        # 原始表头只有空格。
        elif not column:
            column = "Unnamed"
        cleaned_columns.append(column)
    df.columns = cleaned_columns
    df = make_unique_columns(df)
    return df

def load_csv(file_path):
    path = validate_file(file_path)
    errors = []
    for encoding in SUPPORTED_ENCODINGS:
        try:
            # 读取完整数据集。
            df = pd.read_csv(path, encoding=encoding)
            # 检查空文件。
            if (df.empty and len(df.columns) == 0):
                raise ValueError("The CSV file is empty.")
            # 读取原始表头信息。
            raw_headers = (read_raw_headers(path, encoding))
            unnamed_positions = (get_unnamed_column_positions(raw_headers))
            df, _ = remove_empty_columns(df, unnamed_positions)
            # 规范化剩余列名。
            df = clean_column_names(df, unnamed_positions)
            return df
        except UnicodeDecodeError as error:
            errors.append(
                f"{encoding}: {error}"
            )
        except pd.errors.EmptyDataError:
            raise ValueError("The CSV file is empty.")
        except pd.errors.ParserError as error:
            raise ValueError(
                f"Unable to parse CSV file: {error}"
            )
    raise ValueError(
        "Unable to decode the CSV file. "
        f"Supported encodings: "
        f"{SUPPORTED_ENCODINGS}. "
        f"Details: {errors}"
    )

def get_loading_info(df):
    return {
        "rows": int(df.shape[0]),
        "columns": int(df.shape[1]),
        "column_names": (df.columns.tolist()),
        "dtypes": {column: str(df[column].dtype) for column in df.columns},
        "missing_values": int(df.isna().sum().sum()),
        "duplicate_rows": int(df.duplicated().sum()),
    }

def load_csv_preview(file_path, nrows=1000):
    path = validate_file(file_path)
    errors = []
    for encoding in SUPPORTED_ENCODINGS:
        try:
            df = pd.read_csv(path, encoding=encoding, nrows=nrows,)
            if df.empty and len(df.columns) == 0:
                raise ValueError("The CSV file is empty.")
            raw_headers = read_raw_headers(path, encoding)
            unnamed_positions = get_unnamed_column_positions(raw_headers)
            # 预览阶段不因空值删除列，避免误删完整数据中的有效列。
            df = clean_column_names(df, unnamed_positions)
            return df
        except UnicodeDecodeError as error:
            errors.append(f"{encoding}: {error}")
        except pd.errors.EmptyDataError:
            raise ValueError("The CSV file is empty.")
        except pd.errors.ParserError as error:
            raise ValueError(f"Unable to parse CSV file: {error}")
    raise ValueError(
        "Unable to decode the CSV file. "
        f"Supported encodings: {SUPPORTED_ENCODINGS}. "
        f"Details: {errors}"
    )

def load_and_prepare_csv(file_path):
    path = validate_file(file_path)
    df = load_csv(path)
    info = get_loading_info(df)
    info["file_path"] = str(path)
    return df, info


# ---------------------------------------------------------------- 多源/多表
def list_tables(file_path, sheets=None):
    """列出文件内的表：csv/txt 为单表，xlsx 每个 sheet 一张表。

    返回 [{"key","label","source","sheet"}, ...]。sheets 可指定只取部分 sheet
    （字符串或字符串列表）；指定的 sheet 不存在时报错。
    """
    path = validate_file(file_path)
    stem = path.stem
    if path.suffix.lower() == ".xlsx":
        if _excel_available():
            available = _list_xlsx_sheets_pandas(path)
        else:
            _warn_excel_fallback()
            from tools.xlsx_reader import list_sheets
            available = list_sheets(path)
        all_names = [s["name"] for s in available]
        if sheets:
            wanted = {sheets} if isinstance(sheets, str) else set(sheets)
            available = [s for s in available if s["name"] in wanted]
            missing = wanted - {s["name"] for s in available}
            if missing:
                raise ValueError(
                    f"Sheet(s) not found: {sorted(missing)}. "
                    f"Available: {all_names}"
                )
        return [
            {
                "key": f"{stem}::{s['name']}",
                "label": f"{stem} :: {s['name']}",
                "source": str(path),
                "sheet": s["name"],
            }
            for s in available
        ]
    return [{"key": stem, "label": stem, "source": str(path), "sheet": None}]


def _frame_from_xlsx_rows(rows):
    """把 xlsx_reader 的二维列表转成 DataFrame，并套用与 CSV 一致的列名清洗。"""
    import pandas as pd
    if not rows:
        return pd.DataFrame()
    headers = [("" if v is None else str(v)) for v in rows[0]]
    width = len(headers)
    normalized = []
    for row in rows[1:]:
        row = list(row)
        if len(row) < width:
            row += [None] * (width - len(row))
        elif len(row) > width:
            row = row[:width]
        normalized.append(row)
    df = pd.DataFrame(normalized, columns=headers)
    unnamed = get_unnamed_column_positions(headers)
    df, _ = remove_empty_columns(df, unnamed)
    df = clean_column_names(df, unnamed)
    return df


def _load_xlsx_table_legacy(path, sheet):
    """缺 openpyxl 时的兜底：标准库 zipfile+XML 解析。"""
    from tools.xlsx_reader import list_sheets, read_sheet
    sheets = list_sheets(path)
    if not sheets:
        raise ValueError(f"No sheets found in {path}")
    if sheet is None:
        chosen = sheets[0]
    else:
        matches = [s for s in sheets if s["name"] == sheet]
        if not matches:
            raise ValueError(
                f"Sheet '{sheet}' not found. Available: {[s['name'] for s in sheets]}"
            )
        chosen = matches[0]
    df = _frame_from_xlsx_rows(read_sheet(path, chosen["target"]))
    if df.empty and len(df.columns) == 0:
        raise ValueError(f"Sheet '{chosen['name']}' is empty.")
    info = get_loading_info(df)
    info.update({"file_path": str(path), "sheet": chosen["name"], "engine": "stdlib"})
    return df, info


def load_xlsx_table(file_path, sheet=None):
    """读取 xlsx 指定 sheet（缺省第一张），返回 (df, info)。

    主路径为 pandas.read_excel(engine="openpyxl")：日期、数值等类型由 pandas
    直接推断，与 CSV 的处理链路一致。仅在环境缺 openpyxl 时降级到内置解析器。
    """
    path = validate_file(file_path)
    if not _excel_available():
        _warn_excel_fallback()
        return _load_xlsx_table_legacy(path, sheet)

    with pd.ExcelFile(path, engine=EXCEL_ENGINE) as xls:
        names = xls.sheet_names
        if not names:
            raise ValueError(f"No sheets found in {path}")
        if sheet is None:
            chosen = names[0]
        else:
            matches = [name for name in names if name == sheet]
            if not matches:
                raise ValueError(
                    f"Sheet '{sheet}' not found. Available: {names}"
                )
            chosen = matches[0]
        df = pd.read_excel(xls, sheet_name=chosen)

    df = _clean_excel_columns(df)
    if df.empty and len(df.columns) == 0:
        raise ValueError(f"Sheet '{chosen}' is empty.")
    info = get_loading_info(df)
    info.update({
        "file_path": str(path),
        "sheet": chosen,
        "engine": EXCEL_ENGINE,
    })
    return df, info


def load_table(file_path, sheet=None):
    """加载单个表：csv/txt 按逗号解析，xlsx 按 sheet 读取。"""
    path = validate_file(file_path)
    if path.suffix.lower() == ".xlsx":
        return load_xlsx_table(path, sheet)
    df = load_csv(path)
    info = get_loading_info(df)
    info["file_path"] = str(path)
    return df, info

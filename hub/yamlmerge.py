"""Geyser の config.yml に、playit.gg からコピーした設定を書き足すための小さな YAML 結合。
対応表・文字・数値と、文字のリスト(「- 値」の並び)を扱う。リストは「[\"a\", \"b\"]」の形で書き込む。"""
import json
import re
KEY = re.compile(r'^(\s*)([A-Za-z0-9_.-]+):(?:\s+(.*?))?\s*$')


def _item(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        s = s[1:-1]
    return s


def flatten(text):
    """貼り付けられた YAML を {('bedrock','port'): '19132', ...} にする。
    「キー:」の下に「- 値」が並んでいれば、そのキーの値をリスト([\"値\", ...] の文字)にする。"""
    out, stack, lists = {}, [], {}   # stack: [(indent, key)]
    last_empty = None                 # 値の無いキー(リストの持ち主の候補): (indent, path)
    for raw in text.replace("\t", "  ").splitlines():
        if raw.lstrip().startswith("#"):
            continue
        line = raw.split(" #")[0].rstrip()
        if not line.strip():
            continue
        ind = len(line) - len(line.lstrip())
        if line.lstrip().startswith("- ") or line.strip() == "-":
            if last_empty and ind >= last_empty[0]:
                lists.setdefault(last_empty[1], []).append(_item(line.lstrip()[1:]))
            continue
        m = KEY.match(line)
        if not m:
            continue
        k, v = m.group(2), m.group(3)
        while stack and stack[-1][0] >= ind:
            stack.pop()
        path = tuple(x[1] for x in stack) + (k,)
        if v in (None, ""):
            stack.append((ind, k))
            last_empty = (ind, path)
        else:
            out[path] = v
            last_empty = None
    for path, items in lists.items():
        out[path] = "[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in items if x) + "]"
    return out


def merge(doc, values):
    """doc(YAML の文字列)の該当キーの値を書き換え、無いキーは親の下に足す。
    同じ節(先頭のキー)の中に、同じ名前のキーが 1 つだけ深い所にあれば、そこへ書く
    (例:playit.gg の bedrock.advertise-addresses → Geyser 2.12 の bedrock.signaling.advertise-addresses)。"""
    lines = doc.splitlines()

    def index():
        pos, stack = {}, []
        for i, raw in enumerate(lines):
            if raw.lstrip().startswith("#") or not raw.strip() or raw.lstrip().startswith("- "):
                continue
            m = KEY.match(raw)
            if not m:
                continue
            ind, k = len(m.group(1)), m.group(2)
            while stack and stack[-1][0] >= ind:
                stack.pop()
            path = tuple(x[1] for x in stack) + (k,)
            pos[path] = (i, ind)
            if m.group(3) in (None, ""):
                stack.append((ind, k))
        return pos

    def block_end(i, ind):
        j = i + 1
        while j < len(lines):
            s = lines[j]
            if s.strip() and not s.lstrip().startswith("#") and (len(s) - len(s.lstrip())) <= ind \
                    and not s.lstrip().startswith("- "):
                break
            j += 1
        while j > i + 1 and not lines[j - 1].strip():
            j -= 1
        return j

    def drop_list(i, ind):
        """i 行目のキーの下に並ぶ「- 値」の行を消す(値を [..] で書き直すため)。"""
        j = i + 1
        while j < len(lines):
            s = lines[j]
            if not s.strip() or s.lstrip().startswith("#"):
                j += 1
                continue
            if s.lstrip().startswith("- ") and (len(s) - len(s.lstrip())) >= ind:
                del lines[j]
                continue
            break

    for path, v in values.items():
        pos = index()
        if path not in pos and len(path) >= 2:
            deeper = [p for p in pos if p[0] == path[0] and p[-1] == path[-1] and len(p) > len(path)]
            if len(deeper) == 1:
                path = deeper[0]
        if path in pos:
            i, ind = pos[path]
            lines[i] = " " * ind + path[-1] + ": " + v
            drop_list(i, ind)
            continue
        # 親をたどって、無い親は作る
        depth = 0
        while depth < len(path) - 1 and path[:depth + 1] in pos:
            depth += 1
        if depth == 0:
            at, ind = len(lines), 0
        else:
            pi, pind = pos[path[:depth]]
            at = block_end(pi, pind)
            # 子のインデントは既存の子に合わせる(無ければ +2)
            ind = pind + 2
            if at > pi + 1:
                for s in lines[pi + 1:at]:
                    if s.strip() and not s.lstrip().startswith("#") and not s.lstrip().startswith("- "):
                        ind = len(s) - len(s.lstrip())
                        break
        new = []
        for d in range(depth, len(path) - 1):
            new.append(" " * (ind + 2 * (d - depth)) + path[d] + ":")
        new.append(" " * (ind + 2 * (len(path) - 1 - depth)) + path[-1] + ": " + v)
        lines[at:at] = new
    return "\n".join(lines) + "\n"

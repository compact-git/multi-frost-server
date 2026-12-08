"""Geyser の config.yml に、playit.gg からコピーした設定を書き足すための小さな YAML 結合(対応表と文字だけ。リストは触らない)。"""
import re
KEY = re.compile(r'^(\s*)([A-Za-z0-9_.-]+):(?:\s+(.*?))?\s*$')

def flatten(text):
    """貼り付けられた YAML(単純な対応表だけ)を {('bedrock','port'): '19132', ...} にする。"""
    out, stack = {}, []   # stack: [(indent, key)]
    for raw in text.replace("\t", "  ").splitlines():
        line = raw.split(" #")[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if not line.strip() or line.lstrip().startswith("- "):
            continue
        m = KEY.match(line)
        if not m:
            continue
        ind, k, v = len(m.group(1)), m.group(2), m.group(3)
        while stack and stack[-1][0] >= ind:
            stack.pop()
        path = tuple(x[1] for x in stack) + (k,)
        if v in (None, ""):
            stack.append((ind, k))
        else:
            out[path] = v
    return out

def merge(doc, values):
    """doc(YAML の文字列)の該当キーの値を書き換え、無いキーは親の下に足す。"""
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
            if s.strip() and not s.lstrip().startswith("#") and (len(s) - len(s.lstrip())) <= ind:
                break
            j += 1
        while j > i + 1 and not lines[j - 1].strip():
            j -= 1
        return j
    for path, v in values.items():
        pos = index()
        if path in pos:
            i, ind = pos[path]
            lines[i] = " " * ind + path[-1] + ": " + v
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
                    if s.strip() and not s.lstrip().startswith("#"):
                        ind = len(s) - len(s.lstrip()); break
        new = []
        for d in range(depth, len(path) - 1):
            new.append(" " * (ind + 2 * (d - depth)) + path[d] + ":")
        new.append(" " * (ind + 2 * (len(path) - 1 - depth)) + path[-1] + ": " + v)
        lines[at:at] = new
    return "\n".join(lines) + "\n"

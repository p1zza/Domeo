import io
import re
import sys
import tokenize


def strip_file(path):
    with open(path, 'rb') as f:
        src_bytes = f.read()
    src = src_bytes.decode('utf-8')
    lines = src.splitlines(keepends=True)
    if lines and not lines[-1].endswith('\n'):
        lines[-1] += '\n'
    remove_lines = set()
    trailing_cut = {}

    toks = list(tokenize.tokenize(io.BytesIO(src_bytes).readline))
    prev_real = None
    for tok in toks:
        if tok.type == tokenize.COMMENT:
            srow, scol = tok.start
            erow, ecol = tok.end
            if srow == erow:
                before = lines[srow - 1][:scol]
                if before.strip() == '':
                    remove_lines.add(srow)
                else:
                    trailing_cut[srow] = max(trailing_cut.get(srow, 0), scol)
            else:
                for r in range(srow, erow + 1):
                    remove_lines.add(r)
        if tok.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT,
                            tokenize.DEDENT, tokenize.ENCODING, tokenize.ENDMARKER):
            prev_real = tok

    out = []
    for idx, line in enumerate(lines, start=1):
        if idx in remove_lines:
            continue
        if idx in trailing_cut:
            line = line[:trailing_cut[idx]].rstrip() + '\n'
            if line.strip() and re.match(r'^\s*(if|elif|else|for|while|with)\b.*:\s*$', line):
                indent = len(line) - len(line.lstrip())
                line = line.rstrip('\n') + ' ' * 0 + '\n' + ' ' * (indent + 4) + 'pass\n'
        out.append(line)

    text = ''.join(out)
    text = re.sub(r'\n{3,}', '\n\n', text)
    with open(path, 'w') as f:
        f.write(text)


for p in sys.argv[1:]:
    strip_file(p)
    print('stripped', p)

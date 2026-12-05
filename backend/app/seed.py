from .db import *
from .catalog import apply_rows
if __name__=='__main__':
    init()
    with tx(True) as c:
        if one(c,'SELECT sku FROM products LIMIT 1'): raise SystemExit('Database already contains products. Use owner imports to change data.')
        for k in ('catalog','customers','history'): apply_rows(c,k,json.loads((ROOT/'seed'/f'{k}.json').read_text(encoding='utf-8')))
    print('Practice data loaded from seed files.')

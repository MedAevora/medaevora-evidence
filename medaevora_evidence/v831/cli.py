"""Independent local evaluation CLI; never writes formal review datasets."""
import argparse,json
from . import benchmark as B
from pathlib import Path

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v831');s=p.add_subparsers(dest='cmd',required=True)
    a=s.add_parser('prepare');a.add_argument('kind',choices=['screen','extract']);a.add_argument('data');a.add_argument('metadata');a.add_argument('vault');a.add_argument('export');a.add_argument('--batch-size',type=int,default=40);a.add_argument('--csv',action='store_true');a.add_argument('--id-col',default='id');a.add_argument('--title-col',default='title');a.add_argument('--abstract-col',default='abstract');a.add_argument('--label-col',default='label');a.add_argument('--confirm-local-permission',action='store_true')
    a=s.add_parser('register');a.add_argument('vault');a.add_argument('model');a.add_argument('prompt');a.add_argument('config')
    a=s.add_parser('submit');a.add_argument('vault');a.add_argument('model_id');a.add_argument('result')
    a=s.add_parser('score');a.add_argument('vault');a.add_argument('--output',required=True)
    a=p.parse_args(args)
    if a.cmd=='prepare':
        if not a.confirm_local_permission:raise ValueError('请先确认数据许可及本人授权，仅本地处理；确认后添加 --confirm-local-permission')
        if a.csv and a.kind!='screen':raise ValueError('CSV 只用于题摘筛选标签')
        rows=B.import_screen(a.data,id_col=a.id_col,title_col=a.title_col,abstract_col=a.abstract_col,label_col=a.label_col) if a.csv else B.read(a.data)
        out=B.prepare(a.kind,rows,B.read(a.metadata),a.vault,a.export,a.batch_size)
    elif a.cmd=='register':out=B.register(a.vault,a.model,B.filehash(a.prompt),B.read(a.config))
    elif a.cmd=='submit':out=B.submit(a.vault,a.model_id,B.read(a.result))
    else:
        if Path(a.output).exists():raise ValueError('评分输出已存在，禁止覆盖')
        result=B.score(a.vault);B.write(a.output,result);out={'status':result['status'],'output':str(a.output),'models':len(result['models']),'records':result['records']}
    print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False));return 0

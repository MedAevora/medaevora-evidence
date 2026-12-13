import argparse,json
from . import evolution as E
from ..access import approve

def main(args):
    p=argparse.ArgumentParser(prog='medaevora-evidence v864');s=p.add_subparsers(dest='cmd',required=True)
    for cmd,fields in [('stage',('archive','sha256','release_root')),('verify-release',('path',)),('backup',('workspace','state','destination')),('verify-backup',('path',)),('restore-copy',('path','destination')),('host-check',('host','location'))]:
        a=s.add_parser(cmd)
        for field in fields:a.add_argument(field)
    a=p.parse_args(args)
    if a.cmd=='stage':
        approve('仅暂存本人通过可信渠道取得的安装包；不运行候选代码');r=E.stage(a.archive,a.sha256,a.release_root)
    elif a.cmd=='verify-release':r=E.verify_release(a.path,runtime=True)
    elif a.cmd=='backup':
        approve('确认全部旧版进程、控制台、专用浏览器和其他写入器已停止；仅在授权本地位置备份敏感科研数据');r=E.snapshot(a.workspace,a.state,a.destination)
    elif a.cmd=='verify-backup':r=E.verify_backup(a.path)
    elif a.cmd=='restore-copy':
        approve('恢复到新的隔离目录供人工核查；不覆盖生产数据、不恢复审批');r=E.restore_copy(a.path,a.destination)
    else:r=E.host_check(a.host,a.location)
    print(json.dumps(r,ensure_ascii=False,indent=2));return 0

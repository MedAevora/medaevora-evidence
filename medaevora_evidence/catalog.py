DB = {
 'pubmed': ('PubMed','https://pubmed.ncbi.nlm.nih.gov/','api'),
 'embase': ('Embase','https://www.embase.com/','api'),
 'cochrane': ('Cochrane CENTRAL','https://www.cochranelibrary.com/advanced-search/search-manager','browser'),
 'wos': ('Web of Science Core Collection','https://www.webofscience.com/','api'),
 'scopus': ('Scopus','https://www.scopus.com/','api'),
 'cnki': ('CNKI 中国知网','https://kns.cnki.net/','browser'),
 'wanfang': ('万方数据','https://s.wanfangdata.com.cn/','browser'),
 'vip': ('维普中文期刊服务平台','https://qikan.cqvip.com/','browser'),
 'sinomed': ('SinoMed 中国生物医学文献数据库','https://www.sinomed.ac.cn/main.jsp','browser'),
 'yiigle': ('中华医学期刊全文数据库','https://www.yiigle.com/','browser'),
}

# Current deployment profile; keep legacy all-ten scope unchanged.
INTERNATIONAL = ('pubmed','embase','cochrane','wos','scopus')
CHINESE = ('cnki','wanfang','vip','sinomed','yiigle')

"""Offline reading guide. No runtime calls to the publisher or a literature service."""

VERSION = '1.6.0'
BOOK = 'A. J. Bard & L. R. Faulkner, Electrochemical Methods: Fundamentals and Applications, 2nd ed., Wiley (2001), ISBN 0-471-04372-9'
BOOK_URL = 'https://search.worldcat.org/isbn/9780471043720'
AN70 = 'https://biologic.net/wp-content/uploads/2021/06/an70_eis_gitt_pitt_4.pdf'

# Pointers to background topics, independent from the specific algorithms and cutoffs.
GUIDE = {
    'EIS': ('1.3.4, 10.1–10.4 (pp. 24–28, 368–388)', '核实扰动幅度、稳态和电极接线。拟合的串联电阻未必等于未补偿电阻。'),
    'GITT': ('1.3.4, 4.4, 8.1–8.2 (pp. 24–28, 148–153, 305–311)', '核实静置平衡与扩散长度。首点电位跳变含采样延迟，不能直接当作欧姆降。'),
    'PITT': ('1.2.4, 4.4, 5.2 (pp. 14–18, 148–153, 161–164)', '核实阶跃后的充电电流和背景。长时单指数衰减也可能来自界面过程。'),
    'CV': ('1.2.4, 6.2, 6.5 (pp. 14–18, 233, 239–243)', '检查充电背景和未补偿电阻。峰对需对应同一反应，峰间距本身不能判定可逆性。'),
    'LSV': ('1.3.4, 3.4, 6.2–6.4 (pp. 24–28, 102–103, 228–239)', '先检查充电背景、欧姆降和传质限制，再解释所选区间的 Tafel 斜率。'),
    'CA': ('1.2.4, 5.2 (pp. 14–18, 161–164)', '区分双电层充电与法拉第电流，单个电位阶跃不足以确认滴定。'),
    'CP': ('1.3.4, 8.1–8.2 (pp. 24–28, 305–311)', '记录电位通道与采样间隔，区分瞬时电位变化和后续极化。'),
    'GCPL': ('1.3.4, 8.1 (pp. 24–28, 305–307)', '核实工步边界及电流方向，积分电量仅覆盖已记录的时间。'),
    'OCV': ('2.1 (pp. 44–46)', '检查静置漂移。开路读数可能包含多种反应贡献。'),
    'HPPC': ('1.2.4, 1.3.4, 8.1 (pp. 14–18, 24–28, 305–307)', '标明脉冲时间窗。指定时刻的压差与电流差之比包含极化贡献。'),
    'ZIR': ('1.3.4 (pp. 24–28)', '先确认补偿设置。单点补偿测量无法代替完整的阻抗谱。'),
}
SPECIFIC = {
    'GITT': (
        ('Weppner & Huggins (1977), GITT', 'https://doi.org/10.1149/1.2133112'),
        ('Kang & Chueh, GITT 误差分析', 'https://doi.org/10.1149/1945-7111/ac3940'),
    ),
    'PITT': (('BioLogic AN70, 式 8，长时极限', AN70 + '#page=3'),),
    'EIS': (('Schönleber et al., 线性 KK 筛查基础', 'https://doi.org/10.1016/j.electacta.2014.01.034'),),
}


def method_basis(method, has_spectrum=False):
    if method == 'MIXED':
        sections = GUIDE['EIS'][0] if has_spectrum else '1.2.4, 1.3.4 (pp. 14–18, 24–28)'
        check = '按工步分别核对电位、电流与频率。不同控制方式的区间应分开解释。'
        refs = SPECIFIC['EIS'] if has_spectrum else ()
    elif method in GUIDE:
        sections, check = GUIDE[method]
        refs = SPECIFIC.get(method, ())
    else:
        return None
    return dict(textbook=BOOK, url=BOOK_URL, sections=sections, review=check,
                supplemental=[dict(label=label, url=url) for label, url in refs])

"""Генерация данных и LaTeX-фрагментов для отчёта.

Запуск:  uv run python docs/report/experiments.py
Результат: docs/report/generated/*.tex и docs/report/generated/data.json
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from stats.collector import StatsCollector
from stats.models import (
    SimulationConfig,
    SimulationSourceConfig,
    SimulationWorkerConfig,
)
from stats.simulation import Simulation

OUT = Path(__file__).parent / 'generated'
OUT.mkdir(exist_ok=True)

TYPES = ['production', 'staging', 'test']
INTERVAL = (1.0, 4.0)
SEED = 2026


def build(n_src: int, n_wrk: int, cap: int, mean: float) -> SimulationConfig:
    return SimulationConfig(
        sources=[
            SimulationSourceConfig(
                name=f'agent-{i + 1}',
                source_type=TYPES[i % 3],
                interval_min=INTERVAL[0],
                interval_max=INTERVAL[1],
            )
            for i in range(n_src)
        ],
        workers=[
            SimulationWorkerConfig(
                worker_id=i + 1, priority=i + 1, mean_service_time=mean
            )
            for i in range(n_wrk)
        ],
        buffer_capacity=cap,
    )


def run(cfg: SimulationConfig, bids: int, seed: int = SEED) -> Simulation:
    random.seed(seed)
    sim = Simulation(cfg, StatsCollector())
    sim.run(max_bids=bids)
    return sim


def fmt(value: float, digits: int = 3) -> str:
    return f'{value:.{digits}f}'.replace('.', '{,}')


def worker_cost(mean: float) -> int:
    """Стоимость прибора, руб. (допущение: чем быстрее, тем дороже)"""
    raw = 60000 * (2.0 / mean)
    return int(round(raw / 5000) * 5000)


def system_cost(n_wrk: int, cap: int, mean: float) -> int:
    """Стоимость системы, руб. (приборы + буфер)"""
    return n_wrk * worker_cost(mean) + cap * 5000


# --- сравнительная таблица конфигураций ---

CONFIGS = [
    # (n_src, n_wrk, cap, mean, bids)
    (3, 1, 5, 2.0, 10000),
    (4, 1, 10, 2.0, 10000),
    (4, 2, 10, 2.0, 10000),
    (3, 2, 8, 1.65, 10000),
    (4, 3, 10, 1.8, 10000),
    (4, 3, 10, 2.0, 10000),
    (4, 3, 20, 2.0, 10000),
    (4, 4, 10, 2.0, 10000),
    (5, 3, 10, 1.5, 10000),
    (5, 4, 10, 2.0, 10000),
    (6, 4, 10, 2.0, 10000),
]

rows = []
for n_src, n_wrk, cap, mean, bids in CONFIGS:
    sim = run(build(n_src, n_wrk, cap, mean), bids)
    summary = sim._collector.summary()  # noqa: SLF001
    lam = n_src / ((INTERVAL[0] + INTERVAL[1]) / 2.0)
    mu = n_wrk / mean
    kmin = min((w.utilization for w in summary.workers), default=0.0)
    t_max = max((s.t_total for s in summary.sources), default=0.0)
    t_avg = (
        sum(s.t_total for s in summary.sources) / len(summary.sources)
        if summary.sources
        else 0.0
    )
    rows.append({
        'n_src': n_src, 'n_wrk': n_wrk, 'cap': cap, 'mean': mean,
        'lam': lam, 'mu': mu, 'rho': lam / mu if mu else 0.0,
        'p': summary.p_reject, 't_max': t_max, 't_avg': t_avg,
        'k_min': kmin, 'cost': system_cost(n_wrk, cap, mean),
        'ok': summary.p_reject <= 0.10 and kmin >= 0.90,
    })

header = ('$N_{\\text{ист}}$ & $N_{\\text{пр}}$ & $B$ & $t_{\\text{обсл}}$ & $\\lambda$ & $\\mu$ & $\\rho$'
          ' & $P_{\\text{отк}}$ & $T_{\\text{преб}}^{max}$ & $K_{\\text{исп}}^{min}$ & Стоимость, руб. & Решение \\\\')
lines = [
    '\\begin{longtable}{rrrrrrrrrrrc}',
    '\\caption{Сравнительная таблица конфигураций системы}\\label{tab:configs}\\\\',
    '\\toprule', header, '\\midrule', '\\endfirsthead',
    '\\toprule', header, '\\midrule', '\\endhead',
]
for r in rows:
    verdict = 'да' if r['ok'] else 'нет'
    lines.append(
        f"{r['n_src']} & {r['n_wrk']} & {r['cap']} & {fmt(r['mean'])} & "
        f"{fmt(r['lam'], 2)} & {fmt(r['mu'], 2)} & {fmt(r['rho'], 2)} & "
        f"{fmt(r['p'], 4)} & {fmt(r['t_max'])} & {fmt(r['k_min'], 3)} & "
        f"{r['cost']} & {verdict} \\\\"
    )
lines += ['\\bottomrule', '\\end{longtable}']
(OUT / 'config_table.tex').write_text('\n'.join(lines), encoding='utf-8')

# --- оптимальная конфигурация ---

OPT = (4, 3, 10, 1.8, 10000)
opt_sim = run(build(*OPT[:4]), OPT[4])
opt_summary = opt_sim._collector.summary()  # noqa: SLF001

src_lines = [
    '\\begin{table}[H]', '\\centering',
    '\\caption{Характеристики источников (оптимальная конфигурация)}\\label{tab:opt-sources}',
    '\\begin{tabular}{lrrrrrrr}', '\\toprule',
    'Источник & $n$ & $m$ & $P_{\\text{отк}}$ & $T_{\\text{ож}}$ & $T_{\\text{обсл}}$ & $D_{\\text{ож}}$ & $D_{\\text{обсл}}$ \\\\',
    '\\midrule',
]
for s in opt_summary.sources:
    src_lines.append(
        f"{s.name.replace('_', chr(92) + '_')} & {s.generated} & {s.rejected} & "
        f"{fmt(s.p_reject, 4)} & {fmt(s.t_wait)} & {fmt(s.t_service)} & "
        f"{fmt(s.d_wait)} & {fmt(s.d_service)} \\\\"
    )
src_lines += [
    '\\midrule',
    f"\\multicolumn{{8}}{{l}}{{Общее время реализации: {fmt(opt_summary.total_time)} с}}\\\\",
    '\\bottomrule', '\\end{tabular}', '\\end{table}',
]
(OUT / 'optimum_sources.tex').write_text('\n'.join(src_lines), encoding='utf-8')

wrk_lines = [
    '\\begin{table}[H]', '\\centering',
    '\\caption{Характеристики приборов (оптимальная конфигурация)}\\label{tab:opt-workers}',
    '\\begin{tabular}{lrr}', '\\toprule',
    'Прибор & Обслужено & $K_{\\text{исп}}$ \\\\', '\\midrule',
]
for w in opt_summary.workers:
    wrk_lines.append(f"П{w.worker_id} & {w.served} & {fmt(w.utilization, 4)} \\\\")
wrk_lines += ['\\bottomrule', '\\end{tabular}', '\\end{table}']
(OUT / 'optimum_workers.tex').write_text('\n'.join(wrk_lines), encoding='utf-8')

# --- определение количества реализаций ---

random.seed(SEED)
prec_sim = Simulation(opt_sim.config, StatsCollector())
iterations = prec_sim.run_until_precise(max_iterations=12, start_n=100)

prec_lines = [
    '\\begin{table}[H]', '\\centering',
    '\\caption{Итерационный подбор числа реализаций}\\label{tab:precision}',
    '\\begin{tabular}{rrrr}', '\\toprule',
    'Итерация & $N$ & $p$ & $N\'$ \\\\', '\\midrule',
]
for idx, it in enumerate(iterations, start=1):
    nxt = it.n_next if it.n_next is not None else '--'
    prec_lines.append(f"{idx} & {it.n} & {fmt(it.p, 5)} & {nxt} \\\\")
prec_lines += ['\\bottomrule', '\\end{tabular}', '\\end{table}']
(OUT / 'precision_table.tex').write_text('\n'.join(prec_lines), encoding='utf-8')

# --- календарь событий (пошаговый режим) ---

random.seed(7)
step_sim = Simulation(build(2, 1, 3, 2.0), StatsCollector())
timeline = []
for _ in range(20):
    before = len(step_sim._collector.timeline())  # noqa: SLF001
    step_sim.step()
    timeline.extend(step_sim._collector.timeline()[before:])  # noqa: SLF001

KIND_RU = {
    'stored': 'постановка в буфер',
    'buffer_reject': 'отказ (буфер полон)',
    'tech_reject': 'техпотеря',
    'taken': 'выбор на прибор',
    'done': 'обслуживание завершено',
}
tl_header = '$t$, с & Событие & Источник & Заявка & Слот & Прибор \\\\'
tl_lines = [
    '\\begin{longtable}{rllrrr}',
    '\\caption{Фрагмент календаря событий (пошаговый режим, ОД1)}\\label{tab:timeline}\\\\',
    '\\toprule', tl_header, '\\midrule', '\\endfirsthead',
    '\\toprule', tl_header, '\\midrule', '\\endhead',
]
for ev in timeline:
    tl_lines.append(
        f"{fmt(ev.at)} & {KIND_RU.get(ev.kind.value, ev.kind.value)} & "
        f"{ev.source_name} & {ev.bid_id} & "
        f"{ev.slot if ev.slot is not None else '--'} & "
        f"{ev.worker_id if ev.worker_id is not None else '--'} \\\\"
    )
tl_lines += ['\\bottomrule', '\\end{longtable}']
(OUT / 'timeline_table.tex').write_text('\n'.join(tl_lines), encoding='utf-8')

# --- демонстрация около 50\% отказов ---

DEMO = (3, 1, 5, 2.0, 10000)
demo_sim = run(build(*DEMO[:4]), DEMO[4])
demo_summary = demo_sim._collector.summary()  # noqa: SLF001
demo_data = {
    'p': demo_summary.p_reject,
    't_total': demo_summary.total_time,
    'k': min((w.utilization for w in demo_summary.workers), default=0.0),
}
(OUT / 'demo50.tex').write_text(
    '\\newcommand{\\demoP}{' + fmt(demo_data['p'], 4) + '}\n'
    '\\newcommand{\\demoK}{' + fmt(demo_data['k'], 3) + '}\n',
    encoding='utf-8',
)

# --- макросы оптимальной конфигурации ---

opt_k_min = min((w.utilization for w in opt_summary.workers), default=0.0)
opt_t_max = max((s.t_total for s in opt_summary.sources), default=0.0)
(OUT / 'optimum_macros.tex').write_text(
    '\\newcommand{\\optP}{' + fmt(opt_summary.p_reject, 4) + '}\n'
    '\\newcommand{\\optT}{' + fmt(opt_t_max) + '}\n'
    '\\newcommand{\\optTtotal}{' + fmt(opt_summary.total_time) + '}\n'
    '\\newcommand{\\optK}{' + fmt(opt_k_min, 4) + '}\n'
    '\\newcommand{\\optIters}{' + str(len(iterations)) + '}\n'
    '\\newcommand{\\precN}{' + str(iterations[-1].n) + '}\n'
    '\\newcommand{\\demoPc}{' + fmt(demo_data['p'], 4) + '}\n'
    '\\newcommand{\\optCost}{' + str(system_cost(OPT[1], OPT[2], OPT[3])) + '}\n',
    encoding='utf-8',
)

(OUT / 'data.json').write_text(
    json.dumps(
        {
            'configs': rows,
            'optimum': opt_summary.model_dump(mode='json'),
            'iterations': [it.model_dump(mode='json') for it in iterations],
            'timeline': [ev.model_dump(mode='json') for ev in timeline],
            'demo50': demo_data,
        },
        ensure_ascii=False,
        indent=2,
    ),
    encoding='utf-8',
)

print('Готово. Фрагменты в', OUT)
print('Оптимум:', OPT[:4], '| p =', round(opt_summary.p_reject, 4),
      '| Kmin =', round(opt_k_min, 4), '| Tmax =', round(opt_t_max, 3))
print('Итераций:', len(iterations), '| финальный N =', iterations[-1].n)
print('Демо p =', round(demo_data['p'], 4))

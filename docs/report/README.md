# Сборка отчёта

## Требования

- LaTeX с поддержкой русского языка (`pdflatex`, пакеты `babel-russian`,
  `T2A`, `booktabs`, `longtable`, `float`, `hyperref`). Подойдёт дистрибутив
  TeX Live (`texlive-lang-cyrillic`, `texlive-latex-extra`).
- PlantUML + Java для рендера диаграмм (опционально).
- Python-окружение проекта для генерации таблиц: `uv sync --all-packages --all-extras`.

## Генерация таблиц

```bash
uv run python docs/report/experiments.py
```

Скрипт воспроизводимо (фиксированное зерно) прогоняет имитационную модель и
пишет LaTeX-фрагменты в `docs/report/generated/`.

## Рендер диаграмм (опционально)

```bash
make diagrams
```

Это создаст `img/*.png` из `../diagrams/*.puml`. Если изображений нет,
отчёт всё равно соберётся: рисунки подставляются через `\IfFileExists`.

## Сборка PDF

```bash
make          # или: pdflatex -interaction=nonstopmode report.tex (два раза)
```

Результат: `report.pdf`.

## Структура

- `report.tex` — основной документ.
- `experiments.py` — генератор данных и таблиц отчёта.
- `generated/` — сгенерированные LaTeX-фрагменты и `data.json`.
- `img/` — отрендеренные диаграммы (не обязательны).

Все числовые результаты (стоимость компонентов, интервалы источников и т.п.)
являются явными допущениями для расчёта и при необходимости меняются в
`experiments.py` и `report.tex`.

DIAGRAMS := $(wildcard ../diagrams/*.puml)
IMAGES := $(patsubst ../diagrams/%.puml,img/%.png,$(DIAGRAMS))

.PHONY: all report diagrams clean

all: report

report: report.pdf

report.pdf: report.tex generated/optimum_macros.tex $(wildcard generated/*.tex)
	pdflatex -interaction=nonstopmode report.tex
	pdflatex -interaction=nonstopmode report.tex

diagrams: $(IMAGES)

img/%.png: ../diagrams/%.puml
	@mkdir -p img
	plantuml -tpng -o ../report/img $<

clean:
	rm -f report.aux report.log report.out report.toc report.pdf

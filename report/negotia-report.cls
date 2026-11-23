% negotia-report.cls, version 0.3 (2026-11-12)
% Hebrew (RTL) report with English (LTR) terms, for LuaLaTeX + biber.
% Changelog:
%   0.1  skeleton, fonts, direction commands, boxes, tables, cover fields.
%   0.2  boxes stay inside the margins; English reference list; ragged table columns.
%   0.3  figures and tables stay inside their section.
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{negotia-report}[2026/11/12 v0.1 Negotia preliminary design report]
\LoadClass[12pt,a4paper,oneside]{report}

% --- Page layout: 2.5 cm margins plus 0.5 cm gutter, 1.5 line spacing ---
\RequirePackage[a4paper,margin=2.5cm,bindingoffset=0.5cm,headheight=15pt]{geometry}
\RequirePackage{setspace}
\onehalfspacing

% --- Languages and fonts ---
\RequirePackage[bidi=basic,layout=sectioning.lists.tabular.captions.contents.footnotes,english,provide=*,main=hebrew]{babel}
\RequirePackage{fontspec}
\babelfont{rm}[Scale=1.0]{Times New Roman}
\babelfont[hebrew]{rm}[Scale=1.08]{David CLM}
\babelfont{sf}{Arial}
\babelfont[hebrew]{sf}{Arial Hebrew}
\babelfont{tt}[Scale=0.88]{Courier New}

% --- Direction commands ---
% \en{...}: an English word, name, acronym, number with unit, or range, as one LTR unit.
\newcommand{\en}[1]{\foreignlanguage{english}{#1}}
% \he{...}: Hebrew inside an English environment (diagram labels).
\newcommand{\he}[1]{\foreignlanguage{hebrew}{#1}}
% English environment for diagrams and code.
\newenvironment{ltr}{\begin{otherlanguage}{english}}{\end{otherlanguage}}

% --- Maths, graphics, tables ---
\RequirePackage{amsmath}
\RequirePackage{graphicx}
\RequirePackage[table]{xcolor}
\RequirePackage{array,tabularx,booktabs,multirow}
\RequirePackage{tikz}
\usetikzlibrary{arrows.meta,positioning,shapes.geometric,calc,fit}
\RequirePackage{pgfplots}
\pgfplotsset{compat=1.18}
\usepgfplotslibrary{polar}
\RequirePackage{needspace}
\RequirePackage[section]{placeins}
\RequirePackage{float}
\renewcommand{\labelitemi}{\ensuremath{\bullet}}

\definecolor{ngNavy}{HTML}{14365C}
\definecolor{ngBlue}{HTML}{DDE6F5}
\definecolor{ngOlive}{HTML}{8A8A3A}
\definecolor{ngRed}{HTML}{B00020}
\definecolor{ngOrange}{HTML}{B85C00}
\definecolor{ngGreen}{HTML}{2E7D32}

% Styled table: header row shaded, first column on the right (automatic under RTL).
\newcolumntype{R}{>{\raggedleft\arraybackslash}X}
\newcolumntype{Y}[1]{>{\raggedright\arraybackslash}p{#1}}
\newcolumntype{C}[1]{>{\centering\arraybackslash}p{#1}}
\newcommand{\thead}[1]{\cellcolor{ngBlue}\textbf{#1}}
\renewcommand{\arraystretch}{1.25}

% --- Captions: figures below, tables above, numbered per chapter ---
\RequirePackage[font=small,labelfont=bf,labelsep=colon]{caption}
\captionsetup[table]{position=top,skip=6pt}
\captionsetup[figure]{position=bottom,skip=6pt}

% --- Boxes ---
\RequirePackage[most]{tcolorbox}
% The frame is built left-to-right and the content right-to-left, so the box stays inside the margins.
\newtcolorbox{ngboxinner}[2][]{enhanced,breakable=false,colback=#2!6,colframe=#2,
  coltitle=white,fonttitle=\bfseries\small,arc=2mm,boxrule=0.6pt,
  left=3mm,right=3mm,top=2mm,bottom=2mm,
  before title={\selectlanguage{hebrew}},before upper={\selectlanguage{hebrew}},title={#1}}
\newenvironment{ngbox}[2][]{\par\medskip\begin{otherlanguage}{english}\begin{ngboxinner}[#1]{#2}}
  {\end{ngboxinner}\end{otherlanguage}\par\medskip}
\newenvironment{keybox}[1][המסר המרכזי]{\begin{ngbox}[#1]{ngNavy}}{\end{ngbox}}
\newenvironment{defbox}[1][הגדרה]{\begin{ngbox}[#1]{ngOlive}}{\end{ngbox}}
\newenvironment{warnbox}[1][שימו לב]{\begin{ngbox}[#1]{ngRed}}{\end{ngbox}}
\newenvironment{notebox}[1][הערה]{\begin{ngbox}[#1]{ngOrange}}{\end{ngbox}}

% --- Headings ---
\RequirePackage{titlesec}
\titleformat{\chapter}[hang]{\bfseries\LARGE}{\thechapter}{0.8em}{}
\titlespacing*{\chapter}{0pt}{-10pt}{18pt}
\titleformat{\section}{\bfseries\large}{\thesection}{0.7em}{}
\titleformat{\subsection}{\bfseries\normalsize}{\thesubsection}{0.7em}{}
\setcounter{secnumdepth}{2}
\setcounter{tocdepth}{2}

% --- Header and footer ---
\RequirePackage{fancyhdr}
\newcommand{\ngshorttitle}{}
\fancypagestyle{ngbody}{\fancyhf{}\renewcommand{\headrulewidth}{0.4pt}
  \fancyhead[L]{\small\ngshorttitle}\fancyhead[R]{\small דוח מכין}
  \fancyfoot[C]{\small\thepage}}
\fancypagestyle{plain}{\fancyhf{}\renewcommand{\headrulewidth}{0pt}\fancyfoot[C]{\small\thepage}}

% --- References: IEEE, in order of appearance ---
\RequirePackage[backend=biber,style=ieee,sorting=none]{biblatex}
\RequirePackage[hidelinks,unicode]{hyperref}
% The reference list is English, left to right.
\newcommand{\ngbibliography}{\chapter*{מקורות}\addcontentsline{toc}{chapter}{מקורות}%
  \begin{otherlanguage}{english}\raggedright\printbibliography[heading=none]\end{otherlanguage}}

% --- Cover fields ---
\newcommand{\ngtitlehe}[1]{\def\@ngtitlehe{#1}}
\newcommand{\ngtitleen}[1]{\def\@ngtitleen{#1}}
\newcommand{\ngteam}[1]{\def\@ngteam{#1}}
\newcommand{\ngadvisors}[1]{\def\@ngadvisors{#1}}
\newcommand{\ngdate}[1]{\def\@ngdate{#1}}
\newcommand{\ngcover}{%
  \begin{titlepage}\centering\setstretch{1.2}
  {\large אוניברסיטת בר-אילן\\ המחלקה לניהול, מסלול ניהול טכנולוגיות\\
   סמינריון מחקרי בניהול טכנולוגיות (\en{5523001})\par}
  \vspace{0.6cm}{\large בשיתוף התעשייה האווירית לישראל\par}
  \vfill
  {\Huge\bfseries \@ngtitlehe\par}\vspace{0.6cm}
  {\Large\foreignlanguage{english}{\@ngtitleen}\par}\vspace{1cm}
  {\LARGE דוח מכין\par}{\large\en{Preliminary Design Report}\par}
  \vfill
  {\large \@ngteam\par}\vspace{0.6cm}
  {\large \@ngadvisors\par}\vspace{0.8cm}
  {\large \@ngdate\par}
  \end{titlepage}}

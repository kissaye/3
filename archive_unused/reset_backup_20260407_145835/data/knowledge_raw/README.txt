将制度/规则文件放到本目录后，运行：
python src/build_knowledge_base.py --input-dir data/knowledge_raw --output configs/knowledge_base.yaml

支持：.txt .md .docx .pdf(需安装 pypdf) .csv

CSV字段建议：
- title
- content
- category
- tags (逗号分隔)
- applies_to (逗号分隔：research_competition,infrastructure,operations)
- source

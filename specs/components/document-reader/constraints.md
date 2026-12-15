# Document Reader — Non-Functional Constraints

- **Standard library**, plus `pypdf` for `.pdf`, `python-docx` (module `docx`) for `.docx`, and `beautifulsoup4` (module `bs4`, with Python's built-in `html.parser`) for `.html` and `.htm`. Each is imported only when a file of its format is read.
- **Scale.** Reading a 50-page PDF, a 50-page Word file or a 1 MB HTML page completes in under 10 seconds.

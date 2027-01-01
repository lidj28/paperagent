# Getting started with PaperAgent

[Back to PaperAgent](../README.md)

PaperAgent runs on your computer. You can start with a PDF you already have. The interface currently uses both English and Chinese labels.

## Install on Windows x64

Download `PaperAgent-Setup-1.0.2-x64.exe` from the [v1.0.2 release](https://github.com/lidj28/paperagent/releases/tag/v1.0.2). The installer includes the desktop app, Python runtimes and a local embedding model. You can compare the output of the following command with `SHA256SUMS.txt` on the release page.

```powershell
Get-FileHash .\PaperAgent-Setup-1.0.2-x64.exe -Algorithm SHA256
```

Run the installer and start **PaperAgent** from the Start menu. The desktop app chooses a local port automatically. Use its sidebar to open the library, PDF reader and settings. The localhost links below are for the source installation on port 8200.

The installed app uses `%APPDATA%\PaperAgent\data` by default. The source installation uses a separate `data/` folder in the project. Close the app before backing up the folder. It can contain provider credentials in plain text. Keep backups private.

## Run from source

You’ll need Git, Python 3.11 or newer, Node.js, and npm. Python 3.12 and Node.js 22 are a good starting point.

```sh
git clone --branch v1.0.2 --single-branch https://github.com/lidj28/paperagent.git
cd paperagent
```

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
.\.venv\Scripts\python.exe -m src.main web --host 127.0.0.1 --port 8200
```

### macOS and Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --prefix frontend
npm run build --prefix frontend
.venv/bin/python -m src.main web --host 127.0.0.1 --port 8200
```

Keep the terminal open and visit [your library](http://127.0.0.1:8200/papers). Press **Ctrl+C** to stop PaperAgent. To start it again, run only the last command for your platform from the project folder.

## Upgrading a knowledge base

Close the previous version before starting the new one. Back up your data directory and original documents. The first launch indexes the library for faster pagination and resumes unfinished imports. Keep the original files available. If an item fails, restore its file and choose **重试**. An interrupted item with no active task has a **继续处理** button.

The desktop app and source install use the same local BGE weights for CPU search. Existing vectors are compatible. The small ONNX graph beside `model.safetensors` references that exact file, so keep both files together.

## Read your first paper

Open the [PDF reader](http://127.0.0.1:8200/pdf-reader) and choose **Upload PDF**. Select a passage worth keeping and use the bookmark icon to save it to a project. You can create a project as you save your first excerpt. Add a note about what you want to verify.

Open [your projects](http://127.0.0.1:8200/papers?tab=research&view=projects) to return to that passage, or use [reading history](http://127.0.0.1:8200/papers?tab=research&view=history) to resume where you left off.

## Ask a question about a result

To use AI features, add your model provider in [Settings](http://127.0.0.1:8200/settings). Enter the model name, endpoint, and any credentials your provider requires. Review the provider’s data policy before sharing unpublished material.

In the reader, select text or a figure and include it in your question. Naming the method and what it measures gives PaperAgent a better clue about your interest. For the example on the [homepage](../README.md), try asking *“Does probing hidden states show the model uses syntax at layer 8?”*

Open a paper and start a deep read to choose a saved profile or adjust the budget and tools for that run. Try one paper before selecting a batch in the library. Model calls may incur charges.

## Find related work

Recommendations draw from your library. If you have only one PDF, add papers on a topic you want to explore. In [subscriptions](http://127.0.0.1:8200/papers?tab=scheduler), create a subscription for a source such as arXiv and enter a phrase such as `representation probing`. Start with a manual run. Scheduled collection needs an internet connection and a running PaperAgent service.

Visit [research interests](http://127.0.0.1:8200/papers?tab=research&view=automatic) to see which readings, questions, and notes contributed to a topic. Open [recommendations](http://127.0.0.1:8200/papers?tab=recommended) to see related papers and the reasons for each match. A method match is a lead to investigate. Check the full paper before relying on its conclusions.

If recommendations are empty, check for unread papers in your library and clear any topic or project filter. Papers you’ve started, finished, favorited, or dismissed are excluded from the list.

## Keep your library safe

Back up the `data/` folder and your original PDFs before upgrading. If you configured a custom `DATA_DIR`, back up that folder instead. Stop the service before copying the database.

If the library won’t open, check [service health](http://127.0.0.1:8200/health). If the service is running but the web page is missing, rerun the frontend build command for your platform and restart PaperAgent. If port 8200 is busy, choose a different port in the launch command and use that port in your browser.

## More resources

The detailed guides are currently in Chinese.

[Paper discovery and research projects](PAPER_DISCOVERY.md) · [PDF layout recognition](PDF_REGIONS.md) · [How method matching was evaluated](METHOD_FOCUS_EVAL.md)

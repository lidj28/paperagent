# PaperAgent

**Follow a research question across papers.**

PaperAgent is a local research library with an AI assistant built into the PDF reader. Ask about a figure or equation as you read, collect evidence across papers, and discover related work through the questions you ask.

[Download PaperAgent 1.0.1 for Windows x64](https://github.com/lidj28/paperagent/releases/tag/v1.0.1) · [Get started with PaperAgent](docs/GETTING_STARTED.md)

![A highlighted result on page 4 beside a discussion of what a syntax probe can establish.](docs/images/paperagent-reader.png)

*The PaperAgent reader with a fictional paper and a sample conversation.*

## From one figure to the next paper

In the graph above, a classifier can recover grammatical relations from layer 8 with 91% accuracy. Does the model actually **use** that information?

You can select the result and ask what the experiment proves. Save the passage to a project with your interpretation and the questions you still want to explore. Weeks later, you can jump from your notes back to the exact lines you saved.

That same question can lead you to another paper. In our demo library, asking about *probing hidden states* surfaced a paper on *diagnostic classifiers*. PaperAgent identified the method they shared and linked the recommendation back to page 4.

## A reading list shaped by your research

Follow topics on arXiv, Hugging Face and OpenReview. Semantic Scholar and DBLP are also available when their public endpoints accept requests. The collection history shows errors for each source. As papers arrive, skim their abstracts or ask your model to analyze several at once for contributions, methods, and limitations.

PaperAgent learns which methods interest you from your reading, questions, and notes. You can inspect the sources behind each interest, exclude an irrelevant source, or focus your reading list on a single project.

## What stays on your computer

Your library, notes, and reading history are stored locally by default. Reading, annotation, and recommendations work without an API key.

For PDF conversations and paper analysis, connect a model of your choice. PaperAgent sends the relevant text or figures to the provider you configure.

[Set up PaperAgent and open your first paper →](docs/GETTING_STARTED.md)

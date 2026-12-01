CS121 Assignment 3 - Search Engine

Group Member: Andrew Reed
NetID: reedas1@uci.edu
Student ID: 94006807


--- OVERVIEW ---

This project implements a disk-based search engine for a given webpage corpus. It builds
an inverted index using the corpus data, retrieves documents matching queries, and ranks
the results using a combination of scoring systems (TF-IDF term incidence, cosine
similarity, query-term proximity, and PageRank).

The core index content is stored on the disk. When the engine runs, the compact lexicon
and necessary document metadata are loaded into memory for reference. Postings lists are
retrieved from the binary postings file as needed during retrieval, using the lexicon
file as reference for term postings offsets.


--- REQUIREMENTS ---

The project requires Python3 and dependencies listed in the requirements.txt file at the
project root. Run the following to establish a virtual environment in which to run the
search engine program:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Virtual environment setup is only necessary to perform once.


--- DATABASE SETUP ---

Place the provided dataset under:

`data/raw/`

The assignment was created to accommodate the larger-scale developer dataset.

Data is expected to be in a JSON file format which contains the associated document's
URL, content, and encoding in each entry. Malformed HTML is handled by the parser.


--- BUILDING THE INDEX ---

From the project root, run:

```
python3 -m scripts.build_index
```

To display additional indexing progress and status information, run:

```
python3 -m scripts.build_index --log
```

The process involves constructing the inverted index in-memory for chunks before flushing
when a customizable number of documents have been processed. It continues until finishing,
at which point all partial indexes are merged into the final index files.

Once complete, the index is generated in:

`index/`

The index contains the following files with associated purposes:
- index.sqlite3: contains tables representing the lexicon and important document metadata
                 to be read into memory prior to searching
- postings.bin: contains all postings data in compact binary format
- graph.bin: contains document ID link associations used for PageRank
- pagerank.bin: contains PageRank scores per document, in document ID order

An empty "partials" directory may remain present in the index folder after completion.
All partial index data will already have been merged and serialized into the main index
files by the time index creation is completed.


--- STARTING THE SEARCH ENGINE ---

The index must be generated before starting the search interface.

From the project root, run:

```
python3 -m scripts.search
```

To specify a different index directory, use:

```
python3 -m scripts.search --index-dir path/to/index
```

To specify the maximum number of search results displayed to the user at a time, use:

```
python3 -m scripts.search --results 10
```

(Where 10 is the chosen result count.)

Default values will be assumed if no result count is specified.


--- EXECUTING A SEARCH ---

After starting the search interface, there will be a very short loading period before a
tag shows up indicating a query can be accepted. Type any query and hit "Enter" to
perform a search. For example:

```
Query: your query here
```

The search engine processes the query using the same tokenization/stemming rules as
are used during indexing. Matching documents from the disk-based inverted index are
retrieved; relevance scores are calculated; and highest-ranked results are displayed
with their underlying scores.

Submit an empty query to exit the program.


--- IMPLEMENTED SEARCH FUNCTIONALITY ---

- Query processing: Tokenizes, normalizes and Porter-stems query terms

- Disk-based postings access: Loads the lexicon and retrieves individual posting lists
                              from postings.bin as needed

- Result ranking: Combines normalized TF-IDF term-incidence scoring, cosine similarity,
                  ordered query-term proximity, and normalized PageRank

- Duplicate handling: Eliminates documents with duplicate normalized URLs during index
                      construction

- Document lookup: Uses stored document metadata to map document IDs to their
                   corresponding URLs

- Result presentation: Displays the highest-ranked document URLs and their scores in the
                       console interface.


PROJECT STRUCTURE

The main project components are organized as follows:

- search_engine/: Search engine and indexer implementation
- scripts/: Command-line entry points for index construction and searching
- data/raw/: Input webpage dataset
- index/: Generated index files.
- reports/: Assignment milestone reports.
- requirements.txt: Python dependencies.
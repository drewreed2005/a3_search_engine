'''
storage_schema.py - defines SQLite schemas used by the indexer
'''

# updated storage structure for the index:
# index/
# |—— partials/
# |   |—— partial_00000.sqlite3
# |   |—— partial_00001.sqlite3
# |   |—— ...
# |—— index.sqlite3
# |—— postings.bin
# |—— graph.bin
# |—— pagerank.bin
#
# we're consolidating documents.jsonl and lexicon.json into the index sqlite
# table, since it would be unreasonable to hold it all in memory, but loading
# small fragments of JSON will not be as performant as querying SQL, which i
# had theorized before but not moved forward with implementing
#
# this file defines the sqlite schema for the partial and final index tables
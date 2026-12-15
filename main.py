"""Lanzador de PDF Studio: .venv/bin/python main.py [archivo.pdf ...]"""
import sys

from pdfstudio.app import main

if __name__ == "__main__":
    sys.exit(main())

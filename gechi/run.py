if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    from app.main import main
    raise SystemExit(main())

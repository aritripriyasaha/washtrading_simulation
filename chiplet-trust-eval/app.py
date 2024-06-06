from abci.server import ABCIServer
from example.counter import SimpleCounter


def main():
    app = ABCIServer(app=SimpleCounter())
    app.run()


if __name__ == "__main__":
    main()

from services import greet
from models import User

def main():
    user = User("Ari")
    print(greet(user.name))

if __name__ == "__main__":
    main()

// The `node` program for phones. Apps do not need it, but the tests of Node.js
// do: they start it once for each test.
namespace node {
int Start(int argc, char* argv[]);
}

int main(int argc, char* argv[]) {
  return node::Start(argc, argv);
}

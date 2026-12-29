#include <stdio.h>

long add(long a, long b);
long mul(long a, long b);

long add(long a, long b) {
    return (a + b);
}

long mul(long a, long b) {
    return (a * b);
}

int main(void) {
    long result = add(20, 22);
    printf("%lld\n", (long long)(result));
    printf("%lld\n", (long long)(mul(add(2, 3), 4)));
    return 0;
}

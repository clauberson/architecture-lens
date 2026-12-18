/* import fake.Block; */
// import fake.Line;
package example
    .parser;

import java.util
    .List;
import static java.lang.Math
    .max;
import java.util.*;

final class Tricky {
    String a = "import fake.String; /* not a comment */";
    String b = """
        import fake.TextBlock;
        package fake;
        """;
    char quote = '"';
    char tick = '\'';
    String c = "*/ import fake.After;";
    double value = max(1.5, 2.5);
    List<String> values;
}

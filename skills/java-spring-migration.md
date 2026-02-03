---
name: java-spring-migration
description: Migrate legacy Java Spring applications to Spring Boot 3.x with modern patterns
tags: [java, spring, spring-boot, developer]
---

## Procedure

1. **Analyze the legacy code structure**
   - Identify Spring XML configurations
   - Locate existing annotations
   - Map service dependencies

2. **Convert XML to Java Config**
   - Replace `applicationContext.xml` with `@Configuration` classes
   - Convert bean definitions to `@Bean` methods
   - Migrate property placeholders to `@Value` or `@ConfigurationProperties`

3. **Update Spring Boot dependencies**
   - Replace legacy Spring dependencies with spring-boot-starter-*
   - Update to Spring Boot 3.x compatible versions
   - Add spring-boot-starter-test for testing

4. **Refactor to modern patterns**
   - Use constructor injection instead of field injection
   - Replace `@Autowired` with constructor parameters
   - Add `@RequiredArgsConstructor` from Lombok if available

5. **Update REST controllers**
   - Migrate from `@Controller` + `@ResponseBody` to `@RestController`
   - Use `ResponseEntity` for complex responses
   - Add proper OpenAPI annotations

6. **Implement proper error handling**
   - Add `@ControllerAdvice` for global exception handling
   - Create custom exception classes
   - Return proper HTTP status codes

## Examples

### Example 1

**Before (XML Configuration):**
```xml
<bean id="userService" class="com.example.UserServiceImpl">
    <property name="repository" ref="userRepository"/>
</bean>
```

**After (Java Config):**
```java
@Configuration
public class ServiceConfig {
    
    @Bean
    public UserService userService(UserRepository repository) {
        return new UserServiceImpl(repository);
    }
}
```

### Example 2

**Before (Field Injection):**
```java
@Service
public class OrderService {
    @Autowired
    private OrderRepository orderRepository;
    
    @Autowired
    private PaymentService paymentService;
}
```

**After (Constructor Injection):**
```java
@Service
@RequiredArgsConstructor
public class OrderService {
    private final OrderRepository orderRepository;
    private final PaymentService paymentService;
}
```

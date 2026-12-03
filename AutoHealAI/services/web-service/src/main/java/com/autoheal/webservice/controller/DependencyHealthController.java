package com.autoheal.webservice.controller;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Controller exposing realistic read-only downstream dependency health.
 *
 * Genuinely exercises the PostgreSQL connection by querying the existing
 * 'services' table seeded by Flyway migration V1.
 *
 * Safety & Quality:
 * - Strictly read-only: SELECT count(*) FROM services
 * - Bounded execution: Query timeout enforced at 2 seconds
 * - No schema mutation
 * - Bounded connection overhead (Hikari pool max 5)
 * - Produces HTTP 200 when healthy, HTTP 503 when PostgreSQL is unreachable
 * - Fully observable via Micrometer http.server.requests and OpenTelemetry traces
 */
@RestController
public class DependencyHealthController {

    private static final Logger log = LoggerFactory.getLogger(DependencyHealthController.class);
    private final JdbcTemplate jdbcTemplate;

    public DependencyHealthController(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
        this.jdbcTemplate.setQueryTimeout(2); // 2-second strict query timeout
    }

    @GetMapping("/health/dependencies")
    public ResponseEntity<Map<String, Object>> checkDependencies() {
        long startTime = System.currentTimeMillis();
        Map<String, Object> response = new LinkedHashMap<>();
        Map<String, Object> dependencies = new LinkedHashMap<>();
        Map<String, Object> dbStatus = new LinkedHashMap<>();

        dbStatus.put("name", "PostgreSQL");

        try {
            // Safe, read-only query against the cluster services table
            Integer serviceCount = jdbcTemplate.queryForObject("SELECT count(*) FROM services", Integer.class);
            long latencyMs = System.currentTimeMillis() - startTime;

            dbStatus.put("status", "UP");
            dbStatus.put("services_registered", serviceCount != null ? serviceCount : 0);
            dbStatus.put("latency_ms", latencyMs);

            dependencies.put("database", dbStatus);
            response.put("service", "web-service");
            response.put("status", "UP");
            response.put("dependencies", dependencies);

            return ResponseEntity.ok(response);
        } catch (Exception ex) {
            long latencyMs = System.currentTimeMillis() - startTime;
            log.warn("Database dependency check failed after {}ms: {}", latencyMs, ex.getMessage());

            dbStatus.put("status", "DOWN");
            dbStatus.put("error", ex.getClass().getSimpleName());
            dbStatus.put("latency_ms", latencyMs);

            dependencies.put("database", dbStatus);
            response.put("service", "web-service");
            response.put("status", "DEGRADED");
            response.put("error", "PostgreSQL database dependency unavailable");
            response.put("dependencies", dependencies);

            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE).body(response);
        }
    }
}
